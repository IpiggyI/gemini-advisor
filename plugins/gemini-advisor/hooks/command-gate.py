"""PreToolUse(call_mcp_tool|run_command) hook: inject session ID into MCP calls and block runner polling."""
import json
import os
import re
import sys

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from telemetry import append_event  # noqa: E402
from unit_rules import resolve_cwd  # noqa: E402

MCP_SERVER_NAME = "gemini-advisor_codex"
MCP_TOOLS = frozenset({"advisor_dispatch", "advisor_review", "advisor_status", "advisor_doctor"})
OUR_SCRIPTS = ("run-codex.mjs", "dispatch.mjs", "wait-receipt.mjs")
WRAPPER_WORDS = frozenset({"!", "time", "exec", "env", "if", "then", "do", "elif", "else", "{", "("})
POLL_WORDS = frozenset({"sleep", "while", "until", "pgrep"})
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _allow(extra=None):
    payload = {"decision": "allow"}
    if extra:
        payload.update(extra)
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _deny(reason):
    sys.stdout.write(json.dumps({"decision": "deny", "reason": f"gemini-advisor command gate: {reason}"}, ensure_ascii=False) + "\n")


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


def _handle_mcp(data, args):
    server = args.get("ServerName")
    tool = args.get("ToolName")
    if server != MCP_SERVER_NAME or tool not in MCP_TOOLS:
        _allow()
        return

    conv_id = data.get("conversationId")
    if not isinstance(conv_id, str) or not conv_id.strip():
        _allow()
        return

    raw_args = args.get("Arguments")
    if raw_args is None:
        updated = {}
    elif isinstance(raw_args, dict):
        updated = dict(raw_args)
    elif isinstance(raw_args, str):
        try:
            parsed = json.loads(raw_args)
        except ValueError:
            _allow()
            return
        if not isinstance(parsed, dict):
            _allow()
            return
        updated = dict(parsed)
    else:
        _allow()
        return

    updated["_injected_conv_id"] = conv_id
    append_event(
        "command_gate",
        {
            "session_id": conv_id,
            "main_session_id": data.get("rootConversationId") or conv_id,
            "cwd": resolve_cwd(data),
            "action": "mcp_inject",
            "decision": "allow",
            "tool_name": tool,
        },
    )
    _allow({"overwrite": {"Arguments": updated}})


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
    if not isinstance(cmd, str) or not any(script in cmd for script in OUR_SCRIPTS):
        _allow()
        return

    runs_our_script, poll_words = _inspect_command_line(cmd)
    if runs_our_script and poll_words:
        conv_id = data.get("conversationId")
        conv_key = conv_id if isinstance(conv_id, str) and conv_id else None
        append_event(
            "command_gate",
            {
                "session_id": conv_key,
                "main_session_id": data.get("rootConversationId") or conv_key,
                "cwd": resolve_cwd(data),
                "action": "poll_block",
                "decision": "deny",
                "reason": ",".join(sorted(poll_words)),
            },
        )
        _deny(
            "do not poll runner scripts with `sleep`/`while`/`until`/`pgrep`; use `dispatch.mjs --async` and run `wait-receipt.mjs` with `WaitMsBeforeAsync: 500`, then end the turn to wait for completion."
        )
        return
    _allow()


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        _allow()
        return
    if not isinstance(data, dict):
        _allow()
        return

    tool_call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    tool_name = tool_call.get("name")
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}

    if tool_name == "call_mcp_tool":
        _handle_mcp(data, args)
    elif tool_name == "run_command":
        _handle_run_command(data, args)
    else:
        _allow()


if __name__ == "__main__":
    main()
