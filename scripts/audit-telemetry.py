#!/usr/bin/env python3
"""Multi-home telemetry and transcript audit tool for gemini-advisor."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import time

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / "plugins" / "gemini-advisor" / "hooks"
if str(HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(HOOKS_DIR))

from unit_rules import (  # noqa: E402
    is_coordination_relpath,
    is_temp_path,
    parse_unit_lines,
)

CLIENT_DIRS = ("antigravity-cli", "antigravity", "antigravity-ide")
RUN_CMD_WRITE_RE = re.compile(
    r"(?:\bsed\s+-i|\bperl\s+-i|\bgit\s+apply\b|\bpatch\b|\btee\b|(?<![<>])>{1,2}(?!\s*/dev/null))",
    re.IGNORECASE,
)
READ_TOOLS = frozenset({"read_file", "view_file", "view_file_outline"})


def parse_timestamp(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    val = raw.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", val):
        dt = datetime.strptime(val, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return dt.timestamp()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _read_jsonl(path, since_ts=None):
    rows = []
    if not path.is_file():
        return rows
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            if since_ts is not None:
                ts = parse_timestamp(obj.get("ts"))
                if ts is not None and ts < since_ts:
                    continue
            rows.append(obj)
    return rows


def _extract_target_path(args):
    if not isinstance(args, dict):
        return ""
    for key in ("Path", "path", "TargetFile", "AbsolutePath", "file_path"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _is_exempt_target(target, workspace_roots):
    if not target:
        return True
    if is_temp_path(target):
        return True
    norm_t = target.replace("\\", "/")
    norm_t_cmp = norm_t.lower() if (len(norm_t) >= 2 and norm_t[1] == ":") else norm_t

    matched_rel = None
    for root in workspace_roots:
        norm_r = root.replace("\\", "/").rstrip("/")
        norm_r_cmp = norm_r.lower() if (len(norm_r) >= 2 and norm_r[1] == ":") else norm_r
        if norm_t_cmp == norm_r_cmp:
            return False
        if norm_t_cmp.startswith(norm_r_cmp + "/"):
            matched_rel = norm_t[len(norm_r) + 1 :]
            break
    if matched_rel is not None:
        return is_coordination_relpath(matched_rel)
    low = norm_t.lower()
    if any(
        f"/{prefix}" in low
        for prefix in (".scratch/", ".memory/", ".gemini-advisor/", ".trellis/", "docs/adr/", "docs/agents/")
    ):
        return True
    clean_rel = norm_t
    while clean_rel.startswith("./"):
        clean_rel = clean_rel[2:]
    return is_coordination_relpath(clean_rel)


RAW_ABS_PATH_RE = re.compile(
    r"(?:[A-Za-z]:(?:\\\\|\\|/)[^\s\"'`,;)]+|/(?:home|Users|srv|mnt|var|opt|root|tmp|etc)/[^\s\"'`,;)]+)"
)


def _norm_repo_key(raw_path):
    s = raw_path.strip().replace("\\", "/").rstrip("/")
    if len(s) >= 2 and s[1] == ":" and s[0].isalpha():
        s = s[0].lower() + s[1:]
    return s


def _flex_path_pattern(norm_path):
    parts = [re.escape(part) for part in norm_path.split("/") if part]
    if norm_path.startswith("/"):
        joined = r"/" + r"[\\/]".join(parts)
    else:
        joined = r"[\\/]".join(parts)
    flags = re.IGNORECASE if (len(norm_path) >= 2 and norm_path[1] == ":") else 0
    return re.compile(joined, flags)


class PathRedactor:
    def __init__(self, enabled, homes):
        self.enabled = enabled
        self.homes = sorted({_norm_repo_key(str(h)) for h in homes if h}, key=len, reverse=True)
        self.repo_map = {}

    def register(self, repo_path):
        if not isinstance(repo_path, str) or not repo_path.strip():
            return None
        key = _norm_repo_key(repo_path)
        if key not in self.repo_map:
            self.repo_map[key] = f"<repo-{len(self.repo_map) + 1}>"
        return self.repo_map[key] if self.enabled else key

    def scrub_note(self, text):
        if not isinstance(text, str):
            return text
        if not self.enabled:
            return text
        out = text
        refs = []
        for raw in sorted(self.repo_map, key=len, reverse=True):
            alias = self.repo_map[raw]
            pat = _flex_path_pattern(raw)
            if pat.search(out):
                refs.append(alias)
                out = pat.sub(alias, out)
        for idx, h in enumerate(self.homes, 1):
            tag = "<home>" if len(self.homes) == 1 else f"<home-{idx}>"
            out = _flex_path_pattern(h).sub(tag, out)
        # Never preserve free-form customer prose or unregistered raw paths in --redact output.
        out = RAW_ABS_PATH_RE.sub("<path>", out)
        unique_refs = list(dict.fromkeys(refs))
        return f"[redacted note; refs: {', '.join(unique_refs)}]" if unique_refs else "[redacted note]"


def _scan_transcript(log_path, session_id, since_ts, known_roots=None):
    rows = []
    try:
        file_mtime = log_path.stat().st_mtime
        with log_path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except OSError:
        return None

    def _effective_ts(row, fallback):
        ts = parse_timestamp(row.get("created_at"))
        return ts if ts is not None else fallback

    in_window_interactive = False
    running_ts = None
    for row in rows:
        running_ts = _effective_ts(row, running_ts)
        eff = running_ts if running_ts is not None else file_mtime
        if row.get("type") == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
            if since_ts is None or eff >= since_ts:
                in_window_interactive = True
                break
        elif row.get("type") == "PLANNER_RESPONSE" and (since_ts is None or eff >= since_ts):
            if any(r.get("type") == "USER_INPUT" and r.get("source") == "USER_EXPLICIT" for r in rows):
                in_window_interactive = True
                break

    if not in_window_interactive:
        return None

    info = {
        "session_id": session_id,
        "deliverable_edit": False,
        "ungated_edits": 0,
        "run_cmd_writes": 0,
        "skill_loaded": False,
        "swarm_used": False,
        "plan_work_suspect": False,
        "roots": set(known_roots or ()),
    }

    turn_start_idx = 0
    running_ts = None
    for idx, row in enumerate(rows):
        running_ts = _effective_ts(row, running_ts)
        eff_ts = running_ts if running_ts is not None else file_mtime
        if row.get("type") == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
            turn_start_idx = idx + 1
            continue
        if row.get("type") != "PLANNER_RESPONSE":
            continue
        if since_ts is not None and eff_ts < since_ts:
            continue

        tcs = row.get("tool_calls") or []
        if not isinstance(tcs, list):
            continue

        for tc in tcs:
            if not isinstance(tc, dict):
                continue
            name = tc.get("name") or ""
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}

            if name in READ_TOOLS:
                target = _extract_target_path(args).replace("\\", "/")
                if target.endswith("skills/orchestration/SKILL.md"):
                    info["skill_loaded"] = True
            elif name == "swarm":
                info["swarm_used"] = True
            elif name == "call_mcp_tool":
                if (
                    args.get("ServerName") == "gemini-advisor_codex"
                    and args.get("ToolName") == "advisor_dispatch"
                ):
                    inner = args.get("Arguments")
                    if isinstance(inner, str):
                        try:
                            inner = json.loads(inner)
                        except ValueError:
                            inner = {}
                    if isinstance(inner, dict) and inner.get("scene") == "work":
                        if not _turn_has_approved_plan(rows[turn_start_idx:idx]):
                            # Suspect if exit_plan_mode also happens in this same session/turn later.
                            later_plan = any(
                                isinstance(r.get("tool_calls"), list)
                                and any(
                                    isinstance(c, dict) and c.get("name") == "exit_plan_mode"
                                    for c in r["tool_calls"]
                                )
                                for r in rows[idx:]
                                if r.get("type") == "PLANNER_RESPONSE"
                            )
                            if later_plan:
                                info["plan_work_suspect"] = True
            elif name == "run_command":
                cmd = str(args.get("CommandLine") or "")
                if RUN_CMD_WRITE_RE.search(cmd):
                    info["run_cmd_writes"] += 1
                if "dispatch.mjs" in cmd and "--scene work" in cmd:
                    if not _turn_has_approved_plan(rows[turn_start_idx:idx]):
                        later_plan = any(
                            isinstance(r.get("tool_calls"), list)
                            and any(
                                isinstance(c, dict) and c.get("name") == "exit_plan_mode"
                                for c in r["tool_calls"]
                            )
                            for r in rows[idx:]
                            if r.get("type") == "PLANNER_RESPONSE"
                        )
                        if later_plan:
                            info["plan_work_suspect"] = True
            elif name in ("write_file", "edit_file"):
                target = _extract_target_path(args)
                if not _is_exempt_target(target, list(info["roots"])):
                    info["deliverable_edit"] = True
                    turn_slice = rows[turn_start_idx : idx + 1]
                    if not _turn_has_approved_plan(turn_slice) and not _turn_has_coding_unit(turn_slice):
                        info["ungated_edits"] += 1
    return info


def _turn_has_approved_plan(slice_rows):
    for i, entry in enumerate(slice_rows):
        if entry.get("type") != "PLANNER_RESPONSE":
            continue
        tcs = entry.get("tool_calls") or []
        if not isinstance(tcs, list):
            continue
        has_epm = any(
            isinstance(tc, dict)
            and tc.get("name") == "exit_plan_mode"
            and parse_unit_lines(str((tc.get("args") or {}).get("plan") or ""))["valid"]
            for tc in tcs
        )
        if not has_epm:
            continue
        for later in slice_rows[i + 1 :]:
            lt = later.get("type")
            content = str(later.get("content") or "")
            if (lt == "GENERIC" and later.get("status") == "DONE" and "Plan mode is off" in content) or (
                lt == "SYSTEM_MESSAGE" and "Plan mode is off" in content
            ):
                return True
    return False


def _turn_has_coding_unit(slice_rows):
    for entry in slice_rows:
        if entry.get("type") != "PLANNER_RESPONSE":
            continue
        content = entry.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        for unit in parse_unit_lines(content)["valid"]:
            if unit["who"] == "self" and not unit["readonly"]:
                return True
    return False


def run_audit(homes, *, since=None, redact=False, all_transcripts=False):
    since_ts = parse_timestamp(since) if since else None
    if since and since_ts is None:
        raise ValueError(f"invalid --since value: {since}")

    redactor = PathRedactor(redact, homes)
    telemetry_events = []
    flag_events = []
    seen_telemetry_lines = set()

    for home in homes:
        home_path = Path(home).expanduser()
        state_dir = home_path / ".gemini-advisor"
        for ev in _read_jsonl(state_dir / "telemetry.jsonl", since_ts):
            sig = json.dumps(ev, sort_keys=True, ensure_ascii=False)
            if sig not in seen_telemetry_lines:
                seen_telemetry_lines.add(sig)
                telemetry_events.append(ev)
        for fl in _read_jsonl(state_dir / "flags.jsonl", since_ts):
            flag_events.append(fl)

    active_sessions = set()
    for ev in telemetry_events:
        for key in ("session_id", "main_session_id"):
            val = ev.get(key)
            if isinstance(val, str) and val.strip():
                active_sessions.add(val.strip())
    for fl in flag_events:
        val = fl.get("main_session_id")
        if isinstance(val, str) and val.strip():
            active_sessions.add(val.strip())

    # Register repo roots early so path redaction stays consistent.
    session_roots = {}
    all_roots = set()
    for ev in telemetry_events:
        cwd_val = ev.get("cwd")
        if cwd_val:
            redactor.register(cwd_val)
            all_roots.add(cwd_val)
            ev_sid = ev.get("main_session_id") or ev.get("session_id")
            if ev_sid:
                session_roots.setdefault(ev_sid, set()).add(cwd_val)

    session_start_counts = Counter()
    edit_gate_decisions = Counter()
    edit_gate_reasons = Counter()
    plan_gate_decisions = Counter()
    plan_gate_complex = 0
    command_gate_actions = Counter()
    receipt_gate_decisions = Counter()

    receipts = []
    codex_dispatch_sessions = set()
    scene_counts = Counter()
    error_class_counts = Counter()
    verdict_counts = Counter()
    escalated_count = 0
    blocking_total = 0
    suggestion_total = 0

    for ev in telemetry_events:
        kind = ev.get("event")
        if kind == "session_start":
            session_start_counts[ev.get("card") or "unknown"] += 1
        elif kind == "edit_gate":
            edit_gate_decisions[ev.get("decision") or "unknown"] += 1
            if ev.get("reason_code"):
                edit_gate_reasons[ev["reason_code"]] += 1
        elif kind == "plan_gate":
            plan_gate_decisions[ev.get("decision") or "unknown"] += 1
            if ev.get("is_complex"):
                plan_gate_complex += 1
        elif kind == "command_gate":
            command_gate_actions[ev.get("action") or "unknown"] += 1
        elif kind == "receipt_gate":
            receipt_gate_decisions[ev.get("decision") or "unknown"] += 1
        elif kind == "runner_receipt":
            receipts.append(ev)
            sid = ev.get("main_session_id") or ev.get("session_id")
            if sid:
                codex_dispatch_sessions.add(sid)
            scene_counts[ev.get("scene") or "unknown"] += 1
            error_class_counts[ev.get("error_class") or "unknown"] += 1
            if ev.get("escalated"):
                escalated_count += 1
            if ev.get("verdict"):
                verdict_counts[ev["verdict"]] += 1
            if isinstance(ev.get("blocking_count"), int):
                blocking_total += ev["blocking_count"]
            if isinstance(ev.get("suggestion_count"), int):
                suggestion_total += ev["suggestion_count"]

    interactive_sessions = set()
    deliverable_edit_sessions = set()
    ungated_edit_sessions = set()
    ungated_edit_count = 0
    run_cmd_write_candidates = 0
    skill_loaded_sessions = set()
    swarm_sessions = set()
    plan_work_suspect_sessions = set()

    cutoff_mtime = (since_ts - 86400) if since_ts is not None else None
    seen_conv_ids = set()

    for home in homes:
        gemini_root = Path(home).expanduser() / ".gemini"
        for client_dir in CLIENT_DIRS:
            brain_dir = gemini_root / client_dir / "brain"
            if not brain_dir.is_dir():
                continue
            try:
                conv_entries = list(os.scandir(brain_dir))
            except OSError:
                continue
            for entry in conv_entries:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                conv_id = entry.name
                if conv_id in seen_conv_ids:
                    continue
                if not all_transcripts and conv_id not in active_sessions:
                    continue
                logs_dir = Path(entry.path) / ".system_generated" / "logs"
                target_log = logs_dir / "transcript_full.jsonl"
                if not target_log.is_file():
                    target_log = logs_dir / "transcript.jsonl"
                if not target_log.is_file():
                    continue
                if cutoff_mtime is not None:
                    try:
                        if target_log.stat().st_mtime < cutoff_mtime:
                            continue
                    except OSError:
                        continue
                parsed = _scan_transcript(
                    target_log,
                    conv_id,
                    since_ts,
                    known_roots=session_roots.get(conv_id) or all_roots,
                )
                if parsed is None:
                    continue
                seen_conv_ids.add(conv_id)
                interactive_sessions.add(conv_id)
                if parsed["deliverable_edit"]:
                    deliverable_edit_sessions.add(conv_id)
                if parsed["ungated_edits"] > 0:
                    ungated_edit_sessions.add(conv_id)
                    ungated_edit_count += parsed["ungated_edits"]
                run_cmd_write_candidates += parsed["run_cmd_writes"]
                if parsed["skill_loaded"]:
                    skill_loaded_sessions.add(conv_id)
                if parsed["swarm_used"]:
                    swarm_sessions.add(conv_id)
                if parsed["plan_work_suspect"]:
                    plan_work_suspect_sessions.add(conv_id)

    skill_dry_loads = sorted(skill_loaded_sessions - codex_dispatch_sessions)
    denom = len(deliverable_edit_sessions)
    dispatch_rate = (len(codex_dispatch_sessions & deliverable_edit_sessions) / denom) if denom else 0.0

    flags_out = []
    for fl in flag_events:
        flags_out.append({
            "ts": fl.get("ts"),
            "main_session_id": fl.get("main_session_id"),
            "last_spec_hash": fl.get("last_spec_hash"),
            "note": redactor.scrub_note(fl.get("note") or ""),
        })

    repos = [
        {"repo": redactor.register(r), "alias": redactor.repo_map[r] if redact else r}
        for r in sorted(redactor.repo_map)
    ]

    return {
        "since": since,
        "redacted": redact,
        "homes_count": len(homes),
        "interactive_sessions": len(interactive_sessions),
        "deliverable_edit_sessions": len(deliverable_edit_sessions),
        "codex_dispatch_sessions": len(codex_dispatch_sessions),
        "deliverable_codex_dispatch_sessions": len(codex_dispatch_sessions & deliverable_edit_sessions),
        "dispatch_rate": round(dispatch_rate, 4),
        "session_start": dict(session_start_counts),
        "edit_gate": {
            "decisions": dict(edit_gate_decisions),
            "reason_codes": dict(edit_gate_reasons),
            "transcript_ungated_edits": ungated_edit_count,
            "transcript_ungated_sessions": len(ungated_edit_sessions),
            "run_command_write_candidates": run_cmd_write_candidates,
        },
        "plan_gate": {
            "decisions": dict(plan_gate_decisions),
            "complex_count": plan_gate_complex,
        },
        "command_gate": dict(command_gate_actions),
        "receipt_gate": dict(receipt_gate_decisions),
        "runner_receipt": {
            "total": len(receipts),
            "by_scene": dict(scene_counts),
            "by_error_class": dict(error_class_counts),
            "escalated": escalated_count,
            "verdicts": dict(verdict_counts),
            "blocking_total": blocking_total,
            "suggestion_total": suggestion_total,
        },
        "skill_dry_loads": {
            "loaded_sessions": len(skill_loaded_sessions),
            "dry_load_sessions": len(skill_dry_loads),
        },
        "anomalies": {
            "swarm_sessions": len(swarm_sessions),
            "plan_phase_work_suspect_sessions": len(plan_work_suspect_sessions),
        },
        "flags": flags_out,
        "repos": repos,
    }


def render_text(report):
    lines = [
        f"# gemini-advisor telemetry audit (since={report['since'] or 'all'}, redacted={report['redacted']})",
        "",
        f"- Interactive sessions: {report['interactive_sessions']}",
        f"- Deliverable edit sessions: {report['deliverable_edit_sessions']}",
        f"- Codex dispatch sessions (on deliverable edits / total): "
        f"{report['deliverable_codex_dispatch_sessions']} / {report['codex_dispatch_sessions']} "
        f"(rate={report['dispatch_rate']:.1%})",
        f"- SessionStart: {report['session_start']}",
        f"- Edit gate: decisions={report['edit_gate']['decisions']} reasons={report['edit_gate']['reason_codes']} "
        f"ungated={report['edit_gate']['transcript_ungated_edits']} ({report['edit_gate']['transcript_ungated_sessions']} sessions) "
        f"run_cmd_write_candidates={report['edit_gate']['run_command_write_candidates']}",
        f"- Plan gate: decisions={report['plan_gate']['decisions']} complex={report['plan_gate']['complex_count']}",
        f"- Command gate: {report['command_gate']}",
        f"- Receipt gate: {report['receipt_gate']}",
        f"- Codex receipts: total={report['runner_receipt']['total']} "
        f"scenes={report['runner_receipt']['by_scene']} escalated={report['runner_receipt']['escalated']} "
        f"errors={report['runner_receipt']['by_error_class']} verdicts={report['runner_receipt']['verdicts']} "
        f"blocking={report['runner_receipt']['blocking_total']} suggestion={report['runner_receipt']['suggestion_total']}",
        f"- Skill dry loads: {report['skill_dry_loads']['dry_load_sessions']} / {report['skill_dry_loads']['loaded_sessions']}",
        f"- Swarm sessions: {report['anomalies']['swarm_sessions']}; "
        f"plan-phase scene=work suspects: {report['anomalies']['plan_phase_work_suspect_sessions']}",
        f"- Repos observed ({len(report['repos'])}): "
        + ", ".join(r["alias"] for r in report["repos"]),
        f"- Flags ({len(report['flags'])}):",
    ]
    for fl in report["flags"]:
        lines.append(f"  - [{fl['ts']}] session={fl['main_session_id']} spec={fl['last_spec_hash']}: {fl['note']}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit gemini-advisor telemetry and transcripts.")
    parser.add_argument("--home", action="append", default=[], help="Home directory (repeatable).")
    parser.add_argument("--since", default=None, help="Filter records on or after YYYY-MM-DD or ISO date.")
    parser.add_argument("--redact", action="store_true", help="Alias repository paths as <repo-N>.")
    parser.add_argument(
        "--all-transcripts",
        action="store_true",
        help="Scan all transcripts matching mtime even if absent from active telemetry or flags.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)

    homes = args.home or [str(Path.home())]
    t0 = time.monotonic()
    report = run_audit(homes, since=args.since, redact=args.redact, all_transcripts=args.all_transcripts)
    report["elapsed_sec"] = round(time.monotonic() - t0, 3)

    if args.json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(render_text(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
