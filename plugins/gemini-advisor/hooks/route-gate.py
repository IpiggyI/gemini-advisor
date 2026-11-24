"""PreToolUse hook: deny an agy-lane swarm dispatch whose route line is wrong.

A swarm add or post_message targeting role-pool members must open with a Route
line matching the member role, the derived Gemini dial, the Antigravity table
cell in routing-profile.md, and a valid basis when above mainstay.
"""
import json
import os
import re
import sys


REASON = "gemini-advisor route gate: "
HEADER = ["Role", "`mainstay`", "`crux`", "`rescue`"]
ROLES = ("explorer", "worker", "advisor")
TIERS = ("mainstay", "crux", "rescue")
MAINSTAY_BASIS = ("key-difficulty", "failure", "user-declaration", "low-confidence")
BASIS = {
    ("explorer", "crux"): ("key-difficulty", "failure", "user-declaration"),
    ("worker", "crux"): ("key-difficulty", "failure", "user-declaration"),
    ("advisor", "crux"): ("low-confidence", "user-declaration"),
    ("explorer", "rescue"): ("failure", "user-declaration"),
    ("worker", "rescue"): ("failure", "user-declaration"),
    ("advisor", "rescue"): ("user-declaration",),
}
CANDIDATE_SEP = " \u203a "
ROW_SEP_RE = re.compile(r":?-{3,}:?")
CANDIDATE_RE = re.compile(r"^([^\[\s]+)(?:\[([^\]]+)\])?$")
ROUTE_RE = re.compile(
    r"^Route: role=(\S+) tier=(\S+) dial=(\S+)(?: basis=(\S+) ref=(.*))?$"
)
ROLE_MEMBER_RE = re.compile(
    r"^(explorer|worker|advisor)(?:-[a-z0-9]+(?:-[a-z0-9]+)*)?$"
)
HOUSEKEEPING_RE = re.compile(r"^(?:narrator|monitor)(?:-[1-9][0-9]*)?$")
MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@(#[A-Za-z0-9_-]+|[A-Za-z0-9_-]+)")
ORCHESTRATOR_SLUGS = {
    "gemini-pro-orchestrator",
    "gemini-pro-orchestrator-argon",
    "gemini-pro-orchestrator-neon",
}
ORCH_DISPLAY_TO_SLUG = {
    "Orchestrator (Carbon)".lower(): "gemini-pro-orchestrator",
    "Orchestrator (Argon)".lower(): "gemini-pro-orchestrator-argon",
    "Orchestrator (Neon)".lower(): "gemini-pro-orchestrator-neon",
}
DISPLAY_MODEL_RE = re.compile(
    r"^gemini\s+([0-9]+(?:\.[0-9]+)?)\s+([a-z0-9]+)\s*\((low|medium|high|xhigh|max)\)$"
)
SLUG_MODEL_RE = re.compile(
    r"^(gemini-[0-9a-z.]+(?:-[0-9a-z.]+)*)-(low|medium|high|xhigh|max)$"
)
BRACKET_MODEL_RE = re.compile(
    r"^(gemini-[0-9a-z.]+(?:-[0-9a-z.]+)*)\[(low|medium|high|xhigh|max)\]$"
)
SWARM_PASSTHROUGH_ACTIONS = ("status", "models", "title", "kill", "channel")

__all__ = ["parse_routing_profile"]


def expand_candidate(candidate):
    match = CANDIDATE_RE.fullmatch(candidate.strip())
    if not match:
        raise ValueError("unparseable candidate %r" % candidate)
    model, efforts = match.group(1), match.group(2)
    if efforts is None:
        return [model]
    dials = []
    for item in efforts.split(","):
        effort = item.strip().replace("*", "")
        if not effort:
            raise ValueError("empty effort in %r" % candidate)
        dials.append("%s[%s]" % (model, effort))
    return dials


def expand_cell(cell):
    dials = []
    seen = set()
    for part in cell.split(CANDIDATE_SEP):
        candidate = part.strip()
        if not candidate:
            continue
        for dial in expand_candidate(candidate):
            if dial not in seen:
                seen.add(dial)
                dials.append(dial)
    dials.sort()
    return dials


def split_row(line):
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    return [part.strip() for part in stripped.strip("|").split("|")]


def parse_routing_profile(text):
    """Return {"antigravity": {role: {tier: [sorted dials]}}} from profile markdown."""
    if not isinstance(text, str):
        raise ValueError("profile text is not a string")
    lines = text.splitlines()
    section = None
    table = None
    index = 0
    while index < len(lines):
        stripped = lines[index].strip()
        if stripped == "## Antigravity candidates":
            section = "antigravity"
            index += 1
            continue
        if stripped.startswith("## "):
            section = None
            index += 1
            continue
        if split_row(stripped) != HEADER:
            index += 1
            continue
        if section != "antigravity" or table is not None:
            raise ValueError("unexpected or duplicate role table")
        if index + 1 >= len(lines):
            raise ValueError("missing role table separator")
        sep_cells = split_row(lines[index + 1])
        if sep_cells is None or len(sep_cells) != 4 or not all(
            ROW_SEP_RE.fullmatch(cell) for cell in sep_cells
        ):
            raise ValueError("missing role table separator")
        parsed = {}
        row_index = index + 2
        while row_index < len(lines) and lines[row_index].strip().startswith("|"):
            cells = split_row(lines[row_index])
            if cells is None or len(cells) != 4:
                raise ValueError("role row does not have 3 tiers")
            role = cells[0]
            if role not in ROLES or role in parsed:
                raise ValueError("invalid or duplicate role %r" % role)
            parsed[role] = {}
            for tier, cell in zip(TIERS, cells[1:]):
                parsed[role][tier] = expand_cell(cell)
            row_index += 1
        if any(role not in parsed for role in ROLES):
            raise ValueError("missing role row")
        table = parsed
        index = row_index
    if table is None:
        raise ValueError("Antigravity role table is missing")
    return {"antigravity": table}


def plugin_root(env):
    root = env.get("PLUGIN_ROOT")
    if isinstance(root, str) and root.strip():
        return root
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_profile(root):
    path = os.path.join(root, "skills", "orchestration", "routing-profile.md")
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        return None, "routing profile unreadable: %s" % exc
    try:
        return parse_routing_profile(text), None
    except ValueError as exc:
        return None, "routing profile unparseable: %s" % exc


def gemini_dials_in_cell(table, role, tier):
    cell = table.get("antigravity", {}).get(role, {}).get(tier, [])
    return [dial for dial in cell if dial.startswith("gemini-")]


def gemini_models_in_profile(table):
    found = set()
    for tiers in table.get("antigravity", {}).values():
        for dials in tiers.values():
            for dial in dials:
                model = dial.split("[", 1)[0]
                if model.startswith("gemini-"):
                    found.add(model)
    return found


def normalize_agy_model(raw):
    """Return (canonical_dial, is_orchestrator) for an Antigravity model string."""
    if not isinstance(raw, str) or not raw.strip():
        return None, False
    text = raw.strip().lower()
    if text in ORCHESTRATOR_SLUGS:
        return text, True
    compact = re.sub(
        r"\s+", " ", re.sub(r"\s*\(\s*", " (", re.sub(r"\s*\)", ")", text))
    ).strip()
    if compact in ORCH_DISPLAY_TO_SLUG:
        return ORCH_DISPLAY_TO_SLUG[compact], True
    match = DISPLAY_MODEL_RE.fullmatch(text)
    if match:
        ver, variant, effort = match.groups()
        return "gemini-%s-%s[%s]" % (ver, variant, effort), False
    match = SLUG_MODEL_RE.fullmatch(text)
    if match:
        model_id, effort = match.groups()
        return "%s[%s]" % (model_id, effort), False
    match = BRACKET_MODEL_RE.fullmatch(text)
    if match:
        model_id, effort = match.groups()
        return "%s[%s]" % (model_id, effort), False
    return None, False


def resolve_transcript_path(transcript_path):
    if not isinstance(transcript_path, str) or not transcript_path.strip():
        return None
    if os.path.basename(transcript_path) == "transcript.jsonl":
        full_path = os.path.join(os.path.dirname(transcript_path), "transcript_full.jsonl")
        if os.path.isfile(full_path):
            return full_path
    return transcript_path


def iter_transcript_reverse(path):
    """Yield parsed JSON dict records from the end of a JSONL transcript."""
    with open(path, "rb") as handle:
        handle.seek(0, os.SEEK_END)
        pos = handle.tell()
        if pos == 0:
            return
        buf = b""
        while True:
            if pos > 0:
                step = min(65536, pos)
                pos -= step
                handle.seek(pos)
                buf = handle.read(step) + buf
            if pos > 0:
                cut = buf.find(b"\n")
                if cut < 0:
                    continue
                chunk = buf[cut + 1:]
                buf = buf[:cut]
            else:
                chunk = buf
                buf = b""
            for raw in reversed(chunk.split(b"\n")):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(obj, dict):
                    yield obj
            if pos <= 0:
                return


def read_session_dial(data):
    """Return (dial, is_orchestrator, error_reason) for the current session."""
    model_name = data.get("modelName")
    if isinstance(model_name, str) and model_name.strip() and model_name.strip().lower() != "auto":
        dial, is_orch = normalize_agy_model(model_name)
        if dial:
            return dial, is_orch, None
        return None, False, "modelName %r is not an anchored Gemini model" % model_name

    transcript_path = resolve_transcript_path(data.get("transcriptPath"))
    if not transcript_path:
        return None, False, "transcriptPath is missing"
    try:
        for obj in iter_transcript_reverse(transcript_path):
            if obj.get("source") == "MODEL" or obj.get("type") == "PLANNER_RESPONSE":
                raw_model = obj.get("model")
                if isinstance(raw_model, str) and raw_model.strip():
                    dial, is_orch = normalize_agy_model(raw_model)
                    if dial:
                        return dial, is_orch, None
                    return None, False, "session model %r is not an anchored Gemini model" % raw_model
    except OSError as exc:
        return None, False, "transcript unreadable: %s" % exc
    return None, False, "no model record in the transcript"


def parse_route(line):
    match = ROUTE_RE.match(line)
    if not match:
        return None
    role, tier, dial, kind, ref = match.groups()
    if kind is not None and (ref is None or ref.strip() == ""):
        return None
    return (role, tier, dial, kind, ref)


def classify_route(text):
    if not isinstance(text, str) or text == "":
        return None, "route line is missing"
    lines = text.splitlines()
    line = lines[0] if lines else ""
    if line == "" or not line.startswith("Route:"):
        return None, "route line is missing"
    parsed = parse_route(line)
    if parsed is None:
        return None, "route line is malformed"
    return parsed, None


def basis_error(role, tier, kind, ref):
    if tier == "mainstay":
        if kind is None:
            return None
        if kind not in MAINSTAY_BASIS:
            return "basis kind %s is not allowed at mainstay; allowed: %s" % (
                kind, ", ".join(MAINSTAY_BASIS))
        if ref is None or ref.strip() == "":
            return "basis ref is empty"
        return None
    if tier == "same-model":
        if kind != "same-model" or ref is None or ref.strip() == "":
            return "same-model requires basis kind same-model and a non-empty ref"
        return None
    allowed = BASIS.get((role, tier))
    if allowed is None:
        return "basis is not defined for %s at %s" % (role, tier)
    if kind is None:
        return "basis is required at %s" % tier
    if kind not in allowed:
        return "basis kind %s is not allowed for %s at %s; allowed: %s" % (
            kind, role, tier, ", ".join(allowed))
    if ref is None or ref.strip() == "":
        return "basis ref is empty"
    return None


def legal_suffix(table, role, tier):
    if table is None or tier not in TIERS or role not in ROLES:
        return ""
    dials = gemini_dials_in_cell(table, role, tier)
    if not dials:
        return ""
    return "; legal dials: %s" % ", ".join(dials)


def with_legal_dials(reason, table, role, tier):
    if not reason or "legal dials:" in reason:
        return reason
    suffix = legal_suffix(table, role, tier)
    return reason + suffix if suffix else reason


def parse_args_object(raw_args):
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        try:
            loaded = json.loads(raw_args)
            if isinstance(loaded, dict):
                return loaded
        except json.JSONDecodeError:
            return None
    return None


def is_swarm_tool(tool_name):
    return tool_name == "swarm" or tool_name.endswith("_swarm")


def is_post_message_tool(tool_name):
    return tool_name == "post_message" or tool_name.endswith("_post_message")


def check_swarm(data, args, env):
    if args is None:
        return "toolCall.args is missing"
    action = args.get("action")
    if action in SWARM_PASSTHROUGH_ACTIONS:
        return None
    if action == "model":
        name = args.get("name")
        if name in (None, "", "coordinator") or (
            isinstance(name, str) and HOUSEKEEPING_RE.fullmatch(name.strip())
        ):
            return None
        return (
            "switching a role-pool member model in place bypasses route checks; "
            "add a replacement member with a Route line in brief"
        )
    if action != "add":
        return "unsupported swarm action: %r" % action

    raw_name = args.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return "swarm member name is required"
    name = raw_name.strip()
    if HOUSEKEEPING_RE.fullmatch(name):
        if args.get("model") in (None, ""):
            return None
        return "narrator and monitor must omit model"

    role_match = ROLE_MEMBER_RE.fullmatch(name)
    if not role_match:
        return (
            "swarm member name %r must start with explorer, worker, or advisor "
            "(lowercase kebab-case)" % name
        )
    role = role_match.group(1)

    workspace = args.get("workspace")
    if role in ("explorer", "advisor") and workspace not in (None, "", "inherit"):
        return "read-only role %s requires workspace inherit" % role
    if role == "advisor" and args.get("fork") not in (None, ""):
        return "advisor must start context-clean without fork"

    session_dial, is_orch, sess_err = read_session_dial(data)
    if role == "worker" and is_orch and workspace not in ("share", "branch"):
        return (
            "Orchestrator session handles single-stream Gemini implementation in-session; "
            "an agy-lane worker requires workspace share or branch"
        )

    root = plugin_root(env)
    table, err = load_profile(root)
    if err:
        return err

    parsed, route_err = classify_route(args.get("brief"))
    if route_err:
        return route_err
    route_role, tier, route_dial, kind, ref = parsed

    if route_role != role:
        return with_legal_dials(
            "route role %s does not match member role %s" % (route_role, role),
            table, role, tier,
        )

    if tier == "same-model":
        if role != "worker":
            return "same-model applies only to a worker member"
        err = basis_error(role, tier, kind, ref)
        if err:
            return err
        if sess_err:
            return "session model unavailable: %s" % sess_err
        if not is_orch:
            session_model = session_dial.split("[", 1)[0]
            if session_model not in gemini_models_in_profile(table):
                return "session model %s is not in the profile" % session_model
        raw_model = args.get("model")
        if raw_model not in (None, ""):
            if not isinstance(raw_model, str):
                return "model is not a string"
            derived_dial, _ = normalize_agy_model(raw_model)
            if not derived_dial:
                return "agy lane model %r is not a recognized Gemini dial" % raw_model
            if derived_dial != session_dial:
                return "same-model requires session model %s; got %s" % (
                    session_dial, derived_dial)
        if route_dial != session_dial:
            return "route dial %s does not match session dial %s" % (
                route_dial, session_dial)
        return None

    if tier not in TIERS:
        return "tier %s is not a routing tier" % tier

    raw_model = args.get("model")
    if not isinstance(raw_model, str) or not raw_model.strip():
        return with_legal_dials("model is required at %s" % tier, table, role, tier)
    derived_dial, derived_is_orch = normalize_agy_model(raw_model)
    if not derived_dial or derived_is_orch or not derived_dial.startswith("gemini-"):
        return with_legal_dials(
            "agy lane model %r is not a supported Gemini dial" % raw_model,
            table, role, tier,
        )
    if route_dial != derived_dial:
        return with_legal_dials(
            "route dial %s does not match derived dial %s" % (route_dial, derived_dial),
            table, role, tier,
        )
    gemini_cell = gemini_dials_in_cell(table, role, tier)
    if derived_dial not in gemini_cell:
        if not gemini_cell:
            return "derived dial %s is outside %s %s on agy lane; no Gemini dials in cell" % (
                derived_dial, role, tier)
        return "derived dial %s is outside %s %s on agy lane; legal dials: %s" % (
            derived_dial, role, tier, ", ".join(gemini_cell))
    err = basis_error(role, tier, kind, ref)
    if err:
        return with_legal_dials(err, table, role, tier)
    return None


def add_matches_member(add_args, target_name):
    raw_name = add_args.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        return False
    base = raw_name.strip()
    if base == target_name:
        return True
    if (add_args.get("n") is not None or add_args.get("tasks") is not None):
        suffix = target_name[len(base):]
        if target_name.startswith(base + "-") and suffix[1:].isdigit():
            return True
    return False


def find_member_add(transcript_path, target_name):
    resolved = resolve_transcript_path(transcript_path)
    if not resolved or not os.path.isfile(resolved):
        return False, None, None
    try:
        for obj in iter_transcript_reverse(resolved):
            tool_calls = obj.get("tool_calls")
            if not isinstance(tool_calls, list):
                continue
            for call in reversed(tool_calls):
                if not isinstance(call, dict):
                    continue
                name = call.get("name")
                if not isinstance(name, str) or not is_swarm_tool(name):
                    continue
                args = parse_args_object(call.get("args"))
                if not args or args.get("action") != "add":
                    continue
                if not add_matches_member(args, target_name):
                    continue
                workspace = args.get("workspace")
                raw_model = args.get("model")
                if isinstance(raw_model, str) and raw_model.strip():
                    dial, _ = normalize_agy_model(raw_model)
                    if dial:
                        return True, dial, workspace
                parsed, err = classify_route(args.get("brief"))
                if not err and parsed is not None:
                    return True, parsed[2], workspace
                return True, None, workspace
    except OSError:
        return False, None, None
    return False, None, None


def with_target_dial(reason, dial):
    if not reason or not dial:
        return reason
    return "%s; target dial is %s" % (reason, dial)


def check_post_message(data, args, env):
    if args is None:
        return "toolCall.args is missing"
    text = args.get("text")
    if not isinstance(text, str):
        return "post_message text is missing"

    mentions = MENTION_RE.findall(text)
    role_targets = []
    broadcast_or_channel = []
    for token in mentions:
        if token == "coordinator" or HOUSEKEEPING_RE.fullmatch(token):
            continue
        if token == "all" or token.startswith("#"):
            broadcast_or_channel.append(token)
        elif ROLE_MEMBER_RE.fullmatch(token):
            role_targets.append(token)

    if not role_targets and not broadcast_or_channel:
        return None

    target_found = False
    target_dial = None
    target_workspace = None
    if len(role_targets) == 1:
        target_found, target_dial, target_workspace = find_member_add(
            data.get("transcriptPath"), role_targets[0]
        )

    root = plugin_root(env)
    table, err = load_profile(root)
    if err:
        return err

    parsed, route_err = classify_route(text)
    if route_err:
        return with_target_dial(route_err, target_dial)
    route_role, tier, route_dial, kind, ref = parsed

    if role_targets:
        roles = {ROLE_MEMBER_RE.fullmatch(token).group(1) for token in role_targets}
        if len(roles) > 1:
            return "post_message mentions multiple roles; send one routed post per role"
        target_role = next(iter(roles))
        if route_role != target_role:
            return with_target_dial(
                with_legal_dials(
                    "route role %s does not match target role %s" % (route_role, target_role),
                    table, target_role, tier,
                ),
                target_dial,
            )

    if route_role not in ROLES:
        return "route role %s is invalid" % route_role

    session_dial, is_orch, sess_err = read_session_dial(data)
    if is_orch and route_role == "worker" and target_found and target_workspace not in ("share", "branch"):
        return (
            "Orchestrator session handles single-stream Gemini implementation in-session; "
            "%s requires workspace share or branch" % role_targets[0]
        )

    if tier == "same-model":
        if route_role != "worker":
            return "same-model applies only to a worker member"
        err = basis_error(route_role, tier, kind, ref)
        if err:
            return with_target_dial(err, target_dial)
        if sess_err:
            return with_target_dial("session model unavailable: %s" % sess_err, target_dial)
        if not is_orch:
            session_model = session_dial.split("[", 1)[0]
            if session_model not in gemini_models_in_profile(table):
                return "session model %s is not in the profile" % session_model
        if route_dial != session_dial:
            return with_target_dial(
                "route dial %s does not match session dial %s" % (route_dial, session_dial),
                target_dial,
            )
    else:
        if tier not in TIERS:
            return "tier %s is not a routing tier" % tier
        gemini_cell = gemini_dials_in_cell(table, route_role, tier)
        if route_dial not in gemini_cell:
            if not gemini_cell:
                return with_target_dial(
                    "route dial %s is outside %s %s on agy lane; no Gemini dials in cell" % (
                        route_dial, route_role, tier),
                    target_dial,
                )
            return with_target_dial(
                "route dial %s is outside %s %s on agy lane; legal dials: %s" % (
                    route_dial, route_role, tier, ", ".join(gemini_cell)),
                target_dial,
            )
        err = basis_error(route_role, tier, kind, ref)
        if err:
            return with_target_dial(with_legal_dials(err, table, route_role, tier), target_dial)

    if target_dial and route_dial != target_dial:
        return "route dial %s does not match %s dial %s" % (
            route_dial, role_targets[0], target_dial)
    return None


def evaluate(raw):
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return "stdin is not valid JSON"
    if not isinstance(data, dict):
        return "stdin is not a JSON object"
    tool_call = data.get("toolCall")
    if not isinstance(tool_call, dict):
        return "toolCall is missing"
    tool_name = tool_call.get("name")
    if not isinstance(tool_name, str) or not tool_name:
        return "toolCall.name is missing"
    args = parse_args_object(tool_call.get("args"))
    if is_swarm_tool(tool_name):
        return check_swarm(data, args, os.environ)
    if is_post_message_tool(tool_name):
        return check_post_message(data, args, os.environ)
    return None


def read_stdin_utf8():
    return sys.stdin.buffer.read().decode("utf-8")


def main():
    try:
        reason = evaluate(read_stdin_utf8())
    except UnicodeDecodeError:
        reason = "stdin is not valid UTF-8"
    except Exception as exc:
        reason = "unexpected error: %s" % exc
    if reason:
        sys.stdout.write(json.dumps({
            "decision": "deny",
            "reason": REASON + reason,
        }) + "\n")
        return
    sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")


if __name__ == "__main__":
    main()
