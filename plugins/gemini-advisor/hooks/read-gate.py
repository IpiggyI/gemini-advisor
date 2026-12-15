"""Record main-conversation file reads without blocking the tool."""
import sys

import gate_core
import gemini_adapter as adapter


def main():
    data = adapter.read_input()
    if data and not adapter.is_subagent(data):
        try:
            session = adapter.load_session(data, require_git=False, target=adapter.read_target(data))
            if session is not None:
                context = (gate_core.read_context if session["partial"] else gate_core.evaluate)(session)
                result = gate_core.read_gate(context)
                adapter.apply_state_patch(data, result["state_patch"])
                adapter.record_read(data, context, session["timeline"])
        except Exception as error:
            print(f"gemini-advisor: Cannot record read: {error}", file=sys.stderr)
    adapter.emit({"decision": "allow"})


if __name__ == "__main__":
    main()
