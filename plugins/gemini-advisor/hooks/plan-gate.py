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
    call = gemini_adapter.as_dict(data.get("toolCall"))
    args = gemini_adapter.as_dict(call.get("args"))
    small_edit = {}
    context = gemini_adapter.evaluate_session(data, small_edit=small_edit)
    plan_text = args.get("plan")
    result = gate_core.plan_gate(context, plan_text)
    if (result["decision"] == "deny" and result["reason_code"] == "no_approved_plan"
            and gemini_adapter.small_edit_allowed(context, small_edit, plan_text=plan_text)):
        result = {"decision": "allow", "reason": ""}
    gemini_adapter.emit({"decision": result["decision"], "reason": result["reason"]})


if __name__ == "__main__":
    main()
