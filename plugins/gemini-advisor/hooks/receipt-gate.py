"""Check review obligations when AGY stops."""
import gate_core
import gemini_adapter as adapter


def main():
    data = adapter.read_input()
    if not data:
        return adapter.emit({"decision": "allow"})
    term = data.get("terminationReason")
    stopping = data.get("continuationActive") is True or (
        isinstance(term, str) and bool(term) and term != "NO_TOOL_CALL")
    if stopping:
        return adapter.emit({"decision": "allow"})
    context = adapter.evaluate_session(data)
    result = gate_core.stop_gate(context, continuation_active=stopping)
    if result["decision"] == "continue":
        return adapter.emit({"decision": "continue", "reason": result["reason"]})
    adapter.emit({"decision": "allow"})


if __name__ == "__main__":
    main()
