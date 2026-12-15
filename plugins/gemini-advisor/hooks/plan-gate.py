"""PreToolUse(exit_plan_mode) hook: verify Unit assignment lines and complex-plan merge receipts."""
import re

import gate_core
import gemini_adapter


COMPLEX_SECTIONS = (
    ("一致结论", re.compile(r"(?:一致结论|agreed\s+conclusions)", re.IGNORECASE)),
    ("采纳增量", re.compile(r"(?:采纳增量|adopted\s+additions)", re.IGNORECASE)),
    ("代码核验排除项", re.compile(r"(?:代码核验排除项|excluded\s+after\s+code\s+check)", re.IGNORECASE)),
    ("待拍板分歧", re.compile(r"(?:待拍板分歧|open\s+disagreements)", re.IGNORECASE)),
)


def main():
    data = gemini_adapter.read_input()
    if not data or gemini_adapter.is_subagent(data):
        gemini_adapter.emit({"decision": "allow", "reason": ""})
        return
    session = gemini_adapter.load_session(data, require_git=False)
    if session is None:
        gemini_adapter.emit({"decision": "allow", "reason": "Transcript unavailable."})
        return

    call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    result = gate_core.plan_gate(gate_core.evaluate(session), args.get("plan"))
    gemini_adapter.apply_state_patch(data, result["state_patch"])
    gemini_adapter.emit({"decision": result["decision"], "reason": result["reason"]})


if __name__ == "__main__":
    main()
