"""PreToolUse(exit_plan_mode) hook: verify Unit assignment lines and complex-plan merge receipts."""
import json
import os
from pathlib import Path
import re
import sys

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from telemetry import append_event  # noqa: E402
from unit_rules import is_subagent, parse_unit_lines, resolve_cwd  # noqa: E402

COMPLEX_MARKER_RE = re.compile(
    r"(?im)^[ \t]*(?:[-*+][ \t]+|#{1,6}[ \t]+)?(?:\*\*|`)?Plan:(?:\*\*|`)?[ \t]*`?complex(?:\*\*|`)?(?:[ \t\r]|$)"
)
CODEX_HASH_RE = re.compile(r"(?:^|[\s\-*+`])(?:\*\*)?Codex:(?:\*\*)?\s*`?([0-9a-fA-F]{64})\b")
COMPLEX_SECTIONS = (
    ("一致结论", re.compile(r"(?:一致结论|agreed\s+conclusions)", re.IGNORECASE)),
    ("采纳增量", re.compile(r"(?:采纳增量|adopted\s+additions)", re.IGNORECASE)),
    ("代码核验排除项", re.compile(r"(?:代码核验排除项|excluded\s+after\s+code\s+check)", re.IGNORECASE)),
    ("待拍板分歧", re.compile(r"(?:待拍板分歧|open\s+disagreements)", re.IGNORECASE)),
)


def _allow():
    sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")


def _deny(reason):
    sys.stdout.write(json.dumps({"decision": "deny", "reason": f"gemini-advisor plan gate: {reason}"}, ensure_ascii=False) + "\n")


def _evaluate_plan(plan, cwd):
    if not isinstance(plan, str) or not plan.strip():
        return (
            "deny",
            "empty_plan",
            False,
            False,
            0,
            "missing or empty plan text. Include at least one line like `Unit: feature-step who=self basis=verified scope` or `Unit: api-core who=codex scene=work basis=isolated backend`.",
        )

    plan = plan.replace("\r\n", "\n").replace("\r", "\n")
    parsed = parse_unit_lines(plan)
    valid_units = parsed["valid"]
    invalid_units = parsed["invalid"]
    is_complex = bool(COMPLEX_MARKER_RE.search(plan))

    if invalid_units:
        bad = invalid_units[0]
        return (
            "deny",
            "invalid_unit",
            False,
            is_complex,
            len(valid_units),
            f"invalid Unit line ({bad['reason']}): `{bad['line']}`. Example: `Unit: backend-api who=codex scene=work basis=isolated module` or `Unit: quick-fix who=self basis=local fix`.",
        )

    if not valid_units:
        return (
            "deny",
            "missing_unit",
            False,
            is_complex,
            0,
            "plan must declare at least one `Unit:` line before calling `exit_plan_mode`. Example: `Unit: step-one who=self basis=verified files` or `Unit: step-two who=codex scene=work basis=backend module`.",
        )

    if is_complex:
        missing_sections = [label for label, pattern in COMPLEX_SECTIONS if not pattern.search(plan)]
        if missing_sections:
            return (
                "deny",
                "complex_missing_sections",
                True,
                True,
                len(valid_units),
                "complex plan (`Plan: complex`) must include the four merge sections: "
                + ", ".join(missing_sections)
                + ".",
            )

        hash_match = CODEX_HASH_RE.search(plan)
        if not hash_match:
            return (
                "deny",
                "complex_missing_codex_hash",
                True,
                True,
                len(valid_units),
                "complex plan (`Plan: complex`) must cite `Codex: <64-hex spec_hash>` from a completed `scene=plan` receipt.",
            )

        spec_hash = hash_match.group(1).lower()
        receipt_path = Path(cwd) / ".gemini-advisor" / "receipts" / f"{spec_hash}.json"
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            receipt = None
        if (
            not isinstance(receipt, dict)
            or receipt.get("scene") != "plan"
            or receipt.get("error_class") != "complete"
        ):
            return (
                "deny",
                "complex_receipt_invalid",
                True,
                True,
                len(valid_units),
                f"`Codex: {spec_hash}` does not resolve to a `complete` `scene=plan` receipt at `{receipt_path}`.",
            )

    return ("allow", "ok", True, is_complex, len(valid_units), None)


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        _allow()
        return
    if not isinstance(data, dict):
        _allow()
        return
    if is_subagent(data):
        _allow()
        return

    conv_id = data.get("conversationId")
    cwd = resolve_cwd(data)
    tool_call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    plan = args.get("plan")

    decision, reason_code, has_unit, is_complex, unit_count, deny_msg = _evaluate_plan(plan, cwd)
    append_event(
        "plan_gate",
        {
            "session_id": conv_id if isinstance(conv_id, str) and conv_id else None,
            "main_session_id": conv_id if isinstance(conv_id, str) and conv_id else None,
            "cwd": cwd,
            "decision": decision,
            "reason_code": reason_code,
            "has_unit": has_unit,
            "is_complex": is_complex,
            "unit_count": unit_count,
        },
    )
    if decision == "deny":
        _deny(deny_msg)
    else:
        _allow()


if __name__ == "__main__":
    main()
