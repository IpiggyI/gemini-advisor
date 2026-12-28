#!/usr/bin/env python3
"""Compare scene metadata with the shipped routing table and the runner's GPT series."""
import re
from pathlib import Path


PLUGIN = Path(__file__).resolve().parents[1] / "plugins/gemini-advisor"
ORCH = PLUGIN / "skills/orchestration"


def preferred_dial(cell):
    model, efforts = cell.split(" › ")[0].rstrip("]").split("[")
    options = efforts.split(", ")
    preferred = options if len(options) == 1 else [item.rstrip("*") for item in options if item.endswith("*")]
    assert len(preferred) == 1, cell
    return f"{model}[{preferred[0]}]"


def main():
    profile = (ORCH / "routing-profile.md").read_text(encoding="utf-8")
    table = profile.split("## Codex scenes")[1].split("\n## ")[0]
    rows = [line.strip("|").split(" | ") for line in table.splitlines() if line.startswith("| ")]
    scenes = set()
    for row in rows[1:]:
        name, mode, default, escalation = (cell.strip() for cell in row)
        assert name not in scenes
        scenes.add(name)
        text = (ORCH / f"scenes/{name}.md").read_text(encoding="utf-8")
        opening, metadata, body = text.split("---\n", 2)
        assert not opening and body.strip()
        fields = dict(line.split(": ", 1) for line in metadata.splitlines())
        assert fields["scene"] == name and fields["mode"] == mode
        assert fields["default_dial"] == preferred_dial(default), fields
        assert fields["escalation_dial"] == preferred_dial(escalation), fields
        assert fields["auto_diff"] == str(name == "review").lower() and fields["after"]
    assert scenes == {"plan", "work", "review"}
    assert {p.stem for p in (ORCH / "scenes").glob("*.md")} == scenes
    source = (PLUGIN / "scripts/codex-models.mjs").read_text(encoding="utf-8")
    series = set(re.findall(r'"(\w+)"', re.search(r"export const GPT_SERIES = \[(.*?)\]", source)[1]))
    used = {preferred_dial(cell.strip()).split("[")[0] for row in rows[1:] for cell in row[2:]}
    assert used and used <= series, (used, series)
    assert set(re.findall(r"`(\w+)`", re.search(r"^- (.*): GPT series;", profile, re.M)[1])) == series, series
    # Ensure explicit Gemini cross-vendor review model matches across card and profile (EN + ZH).
    roots = (ORCH, Path(__file__).resolve().parents[1] / "docs/zh/skills/orchestration")
    models = set()
    for root in roots:
        for fname in ("delegation-card.md", "routing-profile.md"):
            found = re.findall(r'Model="(Gemini [^"]+)"', (root / fname).read_text(encoding="utf-8"))
            assert len(found) == 1, (root / fname, found)
            models.add(found[0])
    assert models == {"Gemini Neon (XHigh)"}, models
    print("PASS  three scene defaults, escalation choices, GPT series and Gemini review model parity")


if __name__ == "__main__":
    main()
