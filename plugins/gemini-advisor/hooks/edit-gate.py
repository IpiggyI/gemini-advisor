"""Check direct deliverable writes against the approved assignment table."""
import gate_core
import gemini_adapter


def main():
    data = gemini_adapter.read_input() or {}
    call = gemini_adapter.as_dict(data.get("toolCall"))
    args = gemini_adapter.as_dict(call.get("args"))
    target = None if gemini_adapter.is_subagent(data) else gemini_adapter.write_target(data, args, skip_temp=True)
    if not target:
        gemini_adapter.emit({"decision": "allow", "reason": ""})
        return
    small_edit = {}
    context = gemini_adapter.evaluate_session(data, small_edit=small_edit)
    result = gate_core.edit_gate(context, target)
    if (result["decision"] == "deny" and result["reason_code"] == "no_approved_plan"
            and gemini_adapter.small_edit_allowed(context, small_edit, target=target)):
        result = {"decision": "allow", "reason": ""}
    gemini_adapter.emit({"decision": result["decision"], "reason": result["reason"]})


if __name__ == "__main__":
    main()
