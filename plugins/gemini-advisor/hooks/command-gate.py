"""Check runner polling, commit acceptance and review attempts."""
import re

import gate_core
import gemini_adapter as adapter

OUR_SCRIPTS = ("run-codex.mjs", "dispatch.mjs", "wait-receipt.mjs")
WRAPPER_WORDS = frozenset({"!", "time", "exec", "env", "if", "then", "do", "elif", "else", "{", "("})
POLL_WORDS = frozenset({"sleep", "while", "until", "pgrep"})
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _allow():
    adapter.emit({"decision": "allow"})


def _deny(reason):
    adapter.emit({"decision": "deny", "reason": f"gemini-advisor command gate: {reason}"})


NODE_VALUE_FLAGS = frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions", "--env-file"})
NODE_EVAL_FLAGS = frozenset({"-e", "--eval", "-p", "--print", "-c", "--check"})


def _tokenize_segments(command_line):
    segments = []
    current = []
    buf = []
    has_token = False
    quote = None
    i = 0
    n = len(command_line)

    def flush_token():
        nonlocal buf, has_token
        if has_token:
            current.append("".join(buf))
            buf = []
            has_token = False

    def flush_segment():
        nonlocal current
        flush_token()
        if current:
            segments.append(current)
            current = []

    while i < n:
        ch = command_line[i]
        if quote == "'":
            if ch == "'":
                quote = None
            else:
                buf.append(ch)
            i += 1
            continue
        if quote == '"':
            if ch == '"':
                quote = None
                i += 1
                continue
            if ch == "\\" and i + 1 < n and command_line[i + 1] in ('"', "\\"):
                buf.append(command_line[i + 1])
                i += 2
                continue
            buf.append(ch)
            i += 1
            continue

        if ch in (";", "&", "|", "\n"):
            flush_segment()
            i += 1
            continue
        if ch in (" ", "\t", "\r"):
            flush_token()
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            has_token = True
            i += 1
            continue
        if ch == "#" and not has_token:
            while i < n and command_line[i] != "\n":
                i += 1
            continue
        if ch == "\\" and i + 1 < n:
            nxt = command_line[i + 1]
            if nxt == "\n":
                i += 2
                continue
            if nxt == "\r" and i + 2 < n and command_line[i + 2] == "\n":
                i += 3
                continue
            if nxt in (" ", "\t", "'", '"', ";", "&", "|"):
                buf.append(nxt)
                has_token = True
                i += 2
                continue
        buf.append(ch)
        has_token = True
        i += 1

    flush_segment()
    return segments


def _node_entrypoint(rest_args):
    i = 0
    while i < len(rest_args):
        arg = rest_args[i]
        if arg in NODE_EVAL_FLAGS:
            return None
        if arg in NODE_VALUE_FLAGS:
            i += 2
            continue
        if arg.startswith("-"):
            i += 1
            continue
        return arg.replace("\\", "/").split("/")[-1].lower()
    return None


def _inspect_command_line(command_line):
    runs_our_script = False
    found_poll_words = set()

    for segment in _tokenize_segments(command_line):
        idx = 0
        while idx < len(segment):
            tok = segment[idx]
            lower = tok.lower()
            if lower in ("while", "until"):
                found_poll_words.add(lower)
                idx += 1
                continue
            if lower in WRAPPER_WORDS or ENV_ASSIGN_RE.match(tok):
                idx += 1
                continue
            break

        if idx >= len(segment):
            continue

        cmd_word = segment[idx].replace("\\", "/").split("/")[-1].lower()
        if cmd_word in POLL_WORDS:
            found_poll_words.add(cmd_word)
        if cmd_word in ("node", "node.exe"):
            entry = _node_entrypoint(segment[idx + 1 :])
            if entry in OUR_SCRIPTS:
                runs_our_script = True

    return runs_our_script, found_poll_words


def _handle_run_command(data, args):
    cmd = args.get("CommandLine")
    if not isinstance(cmd, str):
        _allow()
        return

    runs_our_script, poll_words = False, set()
    if any(script in cmd for script in OUR_SCRIPTS):
        runs_our_script, poll_words = _inspect_command_line(cmd)
    if runs_our_script and poll_words:
        _deny(
            "do not poll runner scripts with `sleep`/`while`/`until`/`pgrep`; use `dispatch.mjs --async` and run `wait-receipt.mjs` with `WaitMsBeforeAsync: 500`, then end the turn to wait for completion."
        )
        return
    if gate_core.is_commit_attempt(cmd):
        result = gate_core.command_gate(adapter.evaluate_session(data), cmd)
        if result["decision"] == "deny":
            _deny(result["reason"])
            return
    _allow()


def main():
    data = adapter.read_input() or {}
    call = adapter.as_dict(data.get("toolCall"))
    args = adapter.as_dict(call.get("args"))
    if call.get("name") == "run_command":
        return _handle_run_command(data, args)
    if call.get("name") == "call_mcp_tool":
        server, tool = args.get("ServerName"), args.get("ToolName")
        if server == "gemini-advisor_codex" and tool == "advisor_review":
            result = gate_core.command_gate(adapter.evaluate_session(data), mcp_server=server, mcp_tool=tool)
            if result["decision"] == "deny":
                return _deny(result["reason"])
    _allow()


if __name__ == "__main__":
    main()
