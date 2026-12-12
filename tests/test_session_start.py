#!/usr/bin/env python3
"""Tests for hooks/session-start.py."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"


def setup_plugin(tmp, *, include_card=True):
    plugin = Path(tmp) / "plugin"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "skills" / "orchestration").mkdir(parents=True)
    shutil.copy2(PLUGIN_ROOT / "plugin.json", plugin / "plugin.json")
    for fname in ("session-start.py", "telemetry.py", "unit_rules.py"):
        shutil.copy2(PLUGIN_ROOT / "hooks" / fname, plugin / "hooks" / fname)
    if include_card:
        (plugin / "skills" / "orchestration" / "delegation-card.md").write_text(
            "Use `node {plugin_root}/scripts/dispatch.mjs` for codex tasks.\n",
            encoding="utf-8",
        )
    return plugin


def run_hook(plugin, payload, home_dir, extra_env=None):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    env["PLUGIN_ROOT"] = str(plugin)
    env.pop("GEMINI_ADVISOR_SKIP_CARD", None)
    if extra_env:
        env.update(extra_env)
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    res = subprocess.run(
        [sys.executable, str(plugin / "hooks" / "session-start.py")],
        input=raw.encode("utf-8"),
        capture_output=True,
        env=env,
    )
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
    assert res.stderr == b"", res.stderr.decode("utf-8", "replace")
    return json.loads(res.stdout.decode("utf-8"))


def case_injection_and_skip():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin(tmp)
        home = Path(tmp) / "home"
        cwd = Path(tmp) / "repo"
        cwd.mkdir()

        out = run_hook(
            plugin,
            {
                "conversationId": "conv-main-1",
                "rootConversationId": "conv-main-1",
                "cwd": str(cwd),
                "modelName": "gemini-4-hydrogen-high",
            },
            home,
        )
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        assert str(plugin.resolve()) in msg and "{plugin_root}" not in msg, out

        # Subagent is skipped.
        sub_out = run_hook(
            plugin,
            {
                "conversationId": "conv-sub-2",
                "rootConversationId": "conv-main-1",
                "cwd": str(cwd),
            },
            home,
        )
        assert sub_out == {}, sub_out

        # Env skip flag disables injection.
        skip_out = run_hook(
            plugin,
            {
                "conversationId": "conv-main-3",
                "rootConversationId": "conv-main-3",
                "cwd": str(cwd),
            },
            home,
            {"GEMINI_ADVISOR_SKIP_CARD": "1"},
        )
        assert skip_out == {}, skip_out

        lines = [json.loads(ln) for ln in (home / ".gemini-advisor" / "telemetry.jsonl").read_text().splitlines()]
        cards = [(ln["card"], ln.get("skip_reason")) for ln in lines]
        assert cards == [("injected", None), ("skipped", "subagent"), ("skipped", "env")], cards
    print("PASS session-start injection, subagent skip, and env skip")


def case_fail_open_and_cleanup():
    with tempfile.TemporaryDirectory() as tmp:
        plugin_no_card = setup_plugin(tmp, include_card=False)
        home = Path(tmp) / "home"
        assert run_hook(plugin_no_card, "not json", home) == {}
        assert run_hook(plugin_no_card, {"conversationId": "c1", "cwd": tmp}, home) == {}

    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin(tmp)
        home = Path(tmp) / "home"
        cwd = Path(tmp) / "repo"
        adv = cwd / ".gemini-advisor"
        for sub in ("pending", "receipts", "running", "state"):
            (adv / sub).mkdir(parents=True)

        pending_spec = (adv / "pending" / "active.json")
        pending_bytes = b'{"scene":"work","objective":"keep me"}\n'
        pending_spec.write_bytes(pending_bytes)
        digest = hashlib.sha256(pending_bytes).hexdigest()

        old_ts = time.time() - (8 * 86400)
        protected_receipt = adv / "receipts" / f"{digest}.json"
        protected_log = adv / "receipts" / f"{digest}.verification-1.log"
        stale_receipt = adv / "receipts" / "deadbeef.json"
        fresh_receipt = adv / "receipts" / "fresh111.json"
        stale_running = adv / "running" / "oldrun.json"
        stale_lock = adv / "state" / "edit-deny-old.lock"
        outside_file = Path(tmp) / "outside.json"
        outside_file.write_text("keep", encoding="utf-8")
        symlink_in_receipts = adv / "receipts" / "link-old.json"

        for f in (protected_receipt, protected_log, stale_receipt, fresh_receipt, stale_running, stale_lock):
            f.write_text("x", encoding="utf-8")
        os.utime(protected_receipt, (old_ts, old_ts))
        os.utime(protected_log, (old_ts, old_ts))
        os.utime(stale_receipt, (old_ts, old_ts))
        os.utime(stale_running, (old_ts, old_ts))
        os.utime(stale_lock, (old_ts, old_ts))
        os.utime(outside_file, (old_ts, old_ts))
        symlink_in_receipts.symlink_to(outside_file)

        run_hook(plugin, {"conversationId": "c2", "rootConversationId": "c2", "cwd": str(cwd)}, home)

        assert protected_receipt.exists(), "protected receipt removed"
        assert protected_log.exists(), "protected verification log removed"
        assert fresh_receipt.exists(), "fresh receipt removed"
        assert not stale_receipt.exists(), "stale receipt kept"
        assert not stale_running.exists(), "stale running marker kept"
        assert not stale_lock.exists(), "stale lock kept"
        assert symlink_in_receipts.is_symlink() and outside_file.exists(), "symlink followed or unlinked"

        # If pending/ cannot be scanned safely (e.g. symlink inside pending/ or dangling pending dir link), skip deleting expired receipts.
        symlink_pending = adv / "pending" / "evil-link.json"
        symlink_pending.symlink_to(outside_file)
        victim_receipt = adv / "receipts" / "victim-old.json"
        victim_receipt.write_text("keep-me", encoding="utf-8")
        os.utime(victim_receipt, (old_ts, old_ts))
        run_hook(plugin, {"conversationId": "c3", "rootConversationId": "c3", "cwd": str(cwd)}, home)
        assert victim_receipt.exists(), "deleted receipt when pending dir contained symlink"

        # Dangling symlink replacing pending/ itself must also protect expired receipts.
        shutil.rmtree(adv / "pending")
        (adv / "pending").symlink_to(Path(tmp) / "does-not-exist-target")
        victim_receipt2 = adv / "receipts" / "victim-dangling.json"
        victim_receipt2.write_text("keep-dangling", encoding="utf-8")
        os.utime(victim_receipt2, (old_ts, old_ts))
        run_hook(plugin, {"conversationId": "c4", "rootConversationId": "c4", "cwd": str(cwd)}, home)
        assert victim_receipt2.exists(), "deleted receipt when pending dir was a dangling symlink"
    print("PASS session-start fail-open and 7-day cleanup with symlink & pending protection")


def main():
    case_injection_and_skip()
    case_fail_open_and_cleanup()
    print("2/2 passed, 0 failed")


if __name__ == "__main__":
    main()
