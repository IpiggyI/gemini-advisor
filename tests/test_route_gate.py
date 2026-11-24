#!/usr/bin/env python3
"""Regression tests for hooks/route-gate.py and hooks.json (Antigravity PreToolUse contract)."""
import json
import os
import re
import subprocess
import sys
import tempfile


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_ROOT = os.path.join(REPO_ROOT, "plugins", "gemini-advisor")
HOOK = os.path.join(PLUGIN_ROOT, "hooks", "route-gate.py")
HOOKS_JSON = os.path.join(PLUGIN_ROOT, "hooks.json")


def run_hook(payload, plugin_root=PLUGIN_ROOT, extra_env=None):
    env = os.environ.copy()
    env["PLUGIN_ROOT"] = plugin_root
    if extra_env:
        for k, v in extra_env.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    raw = (json.dumps(payload, ensure_ascii=False) if isinstance(payload, dict) else payload).encode("utf-8")
    return subprocess.run(
        [sys.executable, HOOK],
        input=raw,
        capture_output=True,
        env=env,
        cwd=plugin_root,
    )


def run_hooks_json_command(command, payload, plugin_root=PLUGIN_ROOT, extra_env=None):
    env = os.environ.copy()
    env["PLUGIN_ROOT"] = plugin_root
    if extra_env:
        for k, v in extra_env.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    raw = (json.dumps(payload, ensure_ascii=False) if isinstance(payload, dict) else payload).encode("utf-8")
    return subprocess.run(
        ["/bin/sh", "-c", command],
        input=raw,
        capture_output=True,
        env=env,
        cwd=plugin_root,
    )


def decode_stream(stream):
    return stream.decode("utf-8") if isinstance(stream, bytes) else stream


def assert_allow(result):
    stdout = decode_stream(result.stdout)
    stderr = decode_stream(result.stderr)
    assert result.returncode == 0, "exit %s stderr=%r stdout=%r" % (
        result.returncode, stderr, stdout)
    assert stderr == "", stderr
    data = json.loads(stdout)
    assert data == {"decision": "allow"}, data


def assert_deny(result, fragment):
    stdout = decode_stream(result.stdout)
    stderr = decode_stream(result.stderr)
    assert result.returncode == 0, "exit %s stderr=%r stdout=%r" % (
        result.returncode, stderr, stdout)
    assert stderr == "", stderr
    data = json.loads(stdout)
    assert data.get("decision") == "deny", data
    reason = data.get("reason", "")
    assert reason.startswith("gemini-advisor route gate: "), reason
    assert fragment in reason, reason


def swarm_payload(args, model_name="auto", transcript_path=None, tool_name="swarm"):
    payload = {
        "hookEventName": "PreToolUse",
        "modelName": model_name,
        "toolCall": {
            "id": "tc-1",
            "name": tool_name,
            "args": args,
        },
    }
    if transcript_path is not None:
        payload["transcriptPath"] = transcript_path
    return payload


def post_payload(text, model_name="auto", transcript_path=None, tool_name="post_message"):
    payload = {
        "hookEventName": "PreToolUse",
        "modelName": model_name,
        "toolCall": {
            "id": "tc-2",
            "name": tool_name,
            "args": {"text": text},
        },
    }
    if transcript_path is not None:
        payload["transcriptPath"] = transcript_path
    return payload


def write_jsonl(path, records):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record) + "\n")


def case_01_hooks_json_structure():
    data = json.load(open(HOOKS_JSON, encoding="utf-8"))
    assert "receipt-gate" in data and "Stop" in data["receipt-gate"], data
    assert "route-gate" in data and "PreToolUse" in data["route-gate"], data
    pre_groups = data["route-gate"]["PreToolUse"]
    assert len(pre_groups) == 1, pre_groups
    matcher = re.compile(pre_groups[0]["matcher"])
    for name in ("swarm", "post_message", "mcp_swarm_board_post_message", "mcp_swarm_swarm"):
        assert matcher.search(name), (matcher.pattern, name)
    assert not matcher.search("run_command"), matcher.pattern


def case_02_malformed_and_missing_fields():
    assert_deny(run_hook("not json"), "valid JSON")
    assert_deny(run_hook({"hookEventName": "PreToolUse"}), "toolCall is missing")
    assert_deny(run_hook({"toolCall": {"name": "swarm"}}), "toolCall.args is missing")


def case_03_unrelated_tool_allowed():
    assert_allow(run_hook({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls"}}}))


def case_04_swarm_passthrough_actions():
    for action in ("status", "models", "title", "kill", "channel"):
        assert_allow(run_hook(swarm_payload({"action": action})))


def case_05_housekeeping_members():
    for name in ("narrator", "narrator-2", "monitor", "monitor-3"):
        assert_allow(run_hook(swarm_payload({"action": "add", "name": name, "brief": "watch"})))
        assert_deny(
            run_hook(swarm_payload({"action": "add", "name": name, "model": "gemini-4-hydrogen-high", "brief": "watch"})),
            "must omit model",
        )


def case_06_non_role_member_name_denied():
    assert_deny(
        run_hook(swarm_payload({"action": "add", "name": "parser", "model": "gemini-4-hydrogen-high", "brief": "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]"})),
        "must start with explorer, worker, or advisor",
    )


def case_07_valid_explorer_mainstay():
    brief = "Route: role=explorer tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
    assert_allow(run_hook(swarm_payload({
        "action": "add",
        "name": "explorer-scan",
        "model": "gemini-4-hydrogen-high",
        "brief": brief,
    })))


def case_08_missing_model_at_mainstay_denied():
    brief = "Route: role=explorer tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
    assert_deny(
        run_hook(swarm_payload({"action": "add", "name": "explorer-scan", "brief": brief})),
        "model is required",
    )


def case_09_readonly_workspace_share_denied():
    brief = "Route: role=explorer tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
    assert_deny(
        run_hook(swarm_payload({
            "action": "add",
            "name": "explorer-scan",
            "model": "gemini-4-hydrogen-high",
            "workspace": "share",
            "brief": brief,
        })),
        "requires workspace inherit",
    )


def case_10_advisor_fork_mainstay_neon_and_empty_cell_denied():
    brief = "Route: role=advisor tier=crux dial=gemini-4-carbon[medium] basis=low-confidence ref=uncertain boundary\nRead preamble."
    assert_deny(
        run_hook(swarm_payload({
            "action": "add",
            "name": "advisor-arch",
            "model": "gemini-4-carbon-medium",
            "fork": "coordinator",
            "brief": brief,
        })),
        "without fork",
    )
    assert_allow(run_hook(swarm_payload({
        "action": "add",
        "name": "advisor-arch",
        "model": "gemini-4-carbon-medium",
        "brief": brief,
    })))
    for model_arg, dial in (
        ("gemini-4-neon-medium", "gemini-4-neon[medium]"),
        ("gemini-4-neon-high", "gemini-4-neon[high]"),
        ("Gemini 4 Neon (High)", "gemini-4-neon[high]"),
    ):
        assert_allow(run_hook(swarm_payload({
            "action": "add",
            "name": "advisor-review",
            "model": model_arg,
            "brief": "Route: role=advisor tier=mainstay dial=%s\nRead preamble." % dial,
        })))
    wrong_mainstay_brief = "Route: role=advisor tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
    res_wrong = run_hook(swarm_payload({
        "action": "add",
        "name": "advisor-arch",
        "model": "gemini-4-hydrogen-high",
        "brief": wrong_mainstay_brief,
    }))
    assert_deny(res_wrong, "outside advisor mainstay")
    assert_deny(res_wrong, "legal dials: gemini-4-neon[high], gemini-4-neon[medium]")

    with tempfile.TemporaryDirectory() as tmp:
        profile_dir = os.path.join(tmp, "skills", "orchestration")
        os.makedirs(profile_dir, exist_ok=True)
        with open(os.path.join(profile_dir, "routing-profile.md"), "w", encoding="utf-8") as handle:
            handle.write(
                "## Antigravity candidates\n\n"
                "| Role | `mainstay` | `crux` | `rescue` |\n"
                "|---|---|---|---|\n"
                "| explorer | gemini-4-hydrogen[high] | gemini-4-hydrogen[xhigh] | gemini-4-carbon[medium*, high] |\n"
                "| worker | gemini-4-hydrogen[high] | gemini-4-carbon[medium] | gemini-4-carbon[high] |\n"
                "| advisor | gpt-6.2-sol[medium*, high] | gemini-4-carbon[medium] | gemini-4-carbon[high] |\n"
            )
        assert_deny(
            run_hook(
                swarm_payload({
                    "action": "add",
                    "name": "advisor-arch",
                    "model": "gemini-4-hydrogen-high",
                    "brief": wrong_mainstay_brief,
                }),
                plugin_root=tmp,
            ),
            "no Gemini dials in cell",
        )


def case_11_worker_and_explorer_crux_with_neon_and_carbon():
    brief = "Route: role=worker tier=crux dial=gemini-4-carbon[medium] basis=key-difficulty ref=three interacting modules\nRead preamble."
    assert_allow(run_hook(swarm_payload({
        "action": "add",
        "name": "worker-api",
        "model": "gemini-4-carbon-medium",
        "workspace": "share",
        "brief": brief,
    })))
    neon_worker_brief = "Route: role=worker tier=crux dial=gemini-4-neon[xhigh] basis=key-difficulty ref=multi-file state transition\nRead preamble."
    assert_allow(run_hook(swarm_payload({
        "action": "add",
        "name": "worker-ui",
        "model": "gemini-4-neon-xhigh",
        "workspace": "share",
        "brief": neon_worker_brief,
    })))
    neon_explorer_brief = "Route: role=explorer tier=crux dial=gemini-4-neon[high] basis=key-difficulty ref=cross-cutting trace\nRead preamble."
    assert_allow(run_hook(swarm_payload({
        "action": "add",
        "name": "explorer-deep",
        "model": "gemini-4-neon-high",
        "brief": neon_explorer_brief,
    })))


def case_12_crux_missing_basis_denied_with_legal_dials():
    brief = "Route: role=worker tier=crux dial=gemini-4-carbon[medium]\nRead preamble."
    res = run_hook(swarm_payload({
        "action": "add",
        "name": "worker-api",
        "model": "gemini-4-carbon-medium",
        "brief": brief,
    }))
    assert_deny(res, "basis is required at crux")
    assert_deny(res, "legal dials: gemini-4-carbon[medium], gemini-4-neon[xhigh]")


def case_13_gpt_and_orchestrator_models_on_tiered_swarm_denied():
    brief = "Route: role=worker tier=mainstay dial=gpt-6.2-sol[medium]\nRead preamble."
    assert_deny(
        run_hook(swarm_payload({
            "action": "add",
            "name": "worker-api",
            "model": "gpt-6.2-sol",
            "brief": brief,
        })),
        "not a supported Gemini dial",
    )
    for orch_model in (
        "gemini-pro-orchestrator",
        "gemini-pro-orchestrator-argon",
        "gemini-pro-orchestrator-neon",
        "Orchestrator (Carbon)",
        "Orchestrator (Argon)",
        "Orchestrator (Neon)",
    ):
        assert_deny(
            run_hook(swarm_payload({
                "action": "add",
                "name": "worker-api",
                "model": orch_model,
                "workspace": "share",
                "brief": "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble.",
            })),
            "not a supported Gemini dial",
        )


def case_14_dial_outside_cell_denied():
    for dial, model_arg in (
        ("gemini-4-neon[medium]", "gemini-4-neon-medium"),
        ("gemini-4-neon[high]", "gemini-4-neon-high"),
    ):
        assert_allow(run_hook(swarm_payload({
            "action": "add",
            "name": "worker-ui",
            "model": model_arg,
            "brief": "Route: role=worker tier=mainstay dial=%s\nRead preamble." % dial,
        })))

    brief = "Route: role=worker tier=mainstay dial=gemini-4-carbon[high]\nRead preamble."
    res = run_hook(swarm_payload({
        "action": "add",
        "name": "worker-api",
        "model": "gemini-4-carbon-high",
        "brief": brief,
    }))
    assert_deny(res, "outside worker mainstay")
    assert_deny(
        res,
        "legal dials: gemini-4-hydrogen[high], gemini-4-hydrogen[xhigh], gemini-4-neon[high], gemini-4-neon[medium]",
    )

    for bad_dial, bad_model in (
        ("gemini-4-hydrogen[medium]", "gemini-4-hydrogen-medium"),
        ("gemini-4-neon[low]", "gemini-4-neon-low"),
        ("gemini-4-neon[xhigh]", "gemini-4-neon-xhigh"),
    ):
        assert_deny(
            run_hook(swarm_payload({
                "action": "add",
                "name": "worker-api",
                "model": bad_model,
                "brief": "Route: role=worker tier=mainstay dial=%s\nRead preamble." % bad_dial,
            })),
            "outside worker mainstay",
        )


def case_15_orchestrator_sessions_require_isolated_workers():
    for display_name, slug in (
        ("Orchestrator (Carbon)", "gemini-pro-orchestrator"),
        ("Orchestrator (Argon)", "gemini-pro-orchestrator-argon"),
        ("Orchestrator (Neon)", "gemini-pro-orchestrator-neon"),
    ):
        same_brief = "Route: role=worker tier=same-model dial=%s basis=same-model ref=skill doctrine\nRead preamble." % slug
        tiered_brief = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
        explorer_brief = "Route: role=explorer tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
        advisor_brief = "Route: role=advisor tier=mainstay dial=gemini-4-neon[high]\nRead preamble."

        # Single-stream (non-isolated) worker dispatches are denied in Orchestrator sessions
        assert_deny(
            run_hook(swarm_payload(
                {"action": "add", "name": "worker-docs", "brief": same_brief},
                model_name=display_name,
            )),
            "requires workspace share or branch",
        )
        assert_deny(
            run_hook(swarm_payload(
                {"action": "add", "name": "worker-api", "model": "gemini-4-hydrogen-high", "workspace": "inherit", "brief": tiered_brief},
                model_name=slug,
            )),
            "requires workspace share or branch",
        )

        # Concurrent isolated workers (share / branch) and read-only explorers/advisors are allowed
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "worker-docs", "workspace": "share", "brief": same_brief},
            model_name=display_name,
        )))
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "worker-docs", "model": slug, "workspace": "branch", "brief": same_brief},
            model_name=slug,
        )))
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "worker-api", "model": "gemini-4-hydrogen-high", "workspace": "share", "brief": tiered_brief},
            model_name=display_name,
        )))
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "explorer-scan", "model": "gemini-4-hydrogen-high", "brief": explorer_brief},
            model_name=display_name,
        )))
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "advisor-review", "model": "gemini-4-neon-high", "brief": advisor_brief},
            model_name=display_name,
        )))


def case_16_same_model_from_transcript_full():
    with tempfile.TemporaryDirectory() as tmp:
        t_compact = os.path.join(tmp, "transcript.jsonl")
        t_full = os.path.join(tmp, "transcript_full.jsonl")
        write_jsonl(t_compact, [
            {"source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "hi"},
        ])
        write_jsonl(t_full, [
            {"source": "MODEL", "type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-xhigh"},
        ])
        brief = "Route: role=worker tier=same-model dial=gemini-4-hydrogen[xhigh] basis=same-model ref=skill doctrine\nRead preamble."
        assert_allow(run_hook(swarm_payload(
            {"action": "add", "name": "worker-docs", "brief": brief},
            model_name="auto",
            transcript_path=t_compact,
        )))


def case_17_same_model_on_explorer_denied():
    brief = "Route: role=explorer tier=same-model dial=gemini-pro-orchestrator basis=same-model ref=docs\nRead preamble."
    assert_deny(
        run_hook(swarm_payload(
            {"action": "add", "name": "explorer-docs", "brief": brief},
            model_name="gemini-pro-orchestrator",
        )),
        "applies only to a worker",
    )


def case_18_swarm_model_action_rules():
    assert_allow(run_hook(swarm_payload({"action": "model", "name": "coordinator", "model": "gemini-4-hydrogen-high"})))
    assert_allow(run_hook(swarm_payload({"action": "model", "name": "narrator", "model": "gemini-4-hydrogen-high"})))
    assert_deny(
        run_hook(swarm_payload({"action": "model", "name": "worker-api", "model": "gemini-4-hydrogen-high"})),
        "switching a role-pool member model in place",
    )


def case_19_post_message_housekeeping_and_missing_route():
    assert_allow(run_hook(post_payload("@coordinator [done] finished")))
    assert_allow(run_hook(post_payload("@narrator user feedback: keep it concise")))
    assert_allow(run_hook(post_payload("[done] summary")))
    assert_deny(run_hook(post_payload("@worker-api fix tests")), "route line is missing")
    assert_deny(
        run_hook(post_payload(
            "Route: role=worker tier=same-model dial=gemini-4-carbon[medium] basis=same-model ref=docs\n@worker-docs update text",
            model_name="auto",
        )),
        "session model unavailable",
    )


def case_20_post_message_transcript_consistency_and_mcp_prefix():
    with tempfile.TemporaryDirectory() as tmp:
        t_path = os.path.join(tmp, "transcript.jsonl")
        add_brief = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
        write_jsonl(t_path, [
            {
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "model": "gemini-pro-orchestrator",
                "tool_calls": [
                    {
                        "name": "swarm",
                        "args": {
                            "action": "add",
                            "name": "worker-api",
                            "model": "gemini-4-hydrogen-high",
                            "workspace": "share",
                            "brief": add_brief,
                        },
                    },
                    {
                        "name": "swarm",
                        "args": {
                            "action": "add",
                            "name": "worker-legacy",
                            "model": "gemini-4-hydrogen-high",
                            "brief": add_brief,
                        },
                    },
                ],
            }
        ])
        good = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\n@worker-api please add edge case check"
        assert_allow(run_hook(post_payload(good, transcript_path=t_path, tool_name="mcp_swarm_board_post_message")))

        non_isolated = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\n@worker-legacy please add edge case check"
        assert_deny(
            run_hook(post_payload(non_isolated, transcript_path=t_path)),
            "worker-legacy requires workspace share or branch",
        )

        wrong_dial = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[xhigh]\n@worker-api please add edge case check"
        assert_deny(
            run_hook(post_payload(wrong_dial, transcript_path=t_path)),
            "does not match worker-api dial gemini-4-hydrogen[high]",
        )

        missing_with_target = "@worker-api please add edge case check"
        assert_deny(
            run_hook(post_payload(missing_with_target, transcript_path=t_path)),
            "target dial is gemini-4-hydrogen[high]",
        )


def case_21_json_encoded_args_and_unparseable_profile():
    brief = "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\nRead preamble."
    payload = {
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "tc-json",
            "name": "swarm",
            "args": json.dumps({
                "action": "add",
                "name": "worker-api",
                "model": "gemini-4-hydrogen-high",
                "brief": brief,
            }),
        },
    }
    assert_allow(run_hook(payload))
    with tempfile.TemporaryDirectory() as tmp:
        assert_deny(run_hook(payload, plugin_root=tmp), "routing profile unreadable")


def case_22_hooks_json_cross_platform_command_and_utf8():
    data = json.load(open(HOOKS_JSON, encoding="utf-8"))
    commands = [
        data["receipt-gate"]["Stop"][0]["command"],
        data["route-gate"]["PreToolUse"][0]["hooks"][0]["command"],
    ]
    for command in commands:
        for forbidden in ('"', "(", ")", "<", ">", "/dev/null", "NUL"):
            assert forbidden not in command, "forbidden %r in %r" % (forbidden, command)

    cmd_path = os.path.join(PLUGIN_ROOT, "hooks", "run-hook.cmd")
    with open(cmd_path, "rb") as handle:
        cmd_bytes = handle.read()
    assert b"\r\n" in cmd_bytes and b"\n" not in cmd_bytes.replace(b"\r\n", b""), (
        "hooks/run-hook.cmd must use CRLF line endings"
    )

    route_cmd = commands[1]
    utf8_allow = swarm_payload({
        "action": "add",
        "name": "worker-zh",
        "model": "gemini-4-hydrogen-high",
        "brief": "Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]\n中文载荷检查",
    })
    utf8_deny = swarm_payload({
        "action": "add",
        "name": "worker-zh",
        "model": "gemini-4-carbon-medium",
        "brief": "Route: role=worker tier=crux dial=gemini-4-carbon[medium]\n缺少依据的中文任务",
    })
    ascii_env = {"PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0", "LC_ALL": "C"}
    assert_allow(run_hook(utf8_allow, extra_env=ascii_env))
    assert_deny(run_hook(utf8_deny, extra_env=ascii_env), "basis is required at crux")

    assert_allow(run_hooks_json_command(route_cmd, utf8_allow))
    assert_deny(run_hooks_json_command(route_cmd, utf8_deny), "basis is required at crux")

    missing_py = run_hooks_json_command(route_cmd, utf8_deny, extra_env={"PATH": ""})
    assert missing_py.returncode == 0, missing_py
    assert json.loads(decode_stream(missing_py.stdout)) == {"decision": "allow"}, missing_py.stdout
    assert "route gate skipped: python runtime missing" in decode_stream(missing_py.stderr), missing_py.stderr
    assert not os.path.exists(os.path.join(PLUGIN_ROOT, "NUL")), "stray NUL file created"


CASES = [
    ("1: hooks.json schema and PreToolUse matcher", case_01_hooks_json_structure),
    ("2: malformed JSON and missing toolCall fields", case_02_malformed_and_missing_fields),
    ("3: unrelated tool allowed", case_03_unrelated_tool_allowed),
    ("4: swarm passthrough actions allowed", case_04_swarm_passthrough_actions),
    ("5: narrator/monitor housekeeping rules", case_05_housekeeping_members),
    ("6: non-role member name denied", case_06_non_role_member_name_denied),
    ("7: valid explorer mainstay add allowed", case_07_valid_explorer_mainstay),
    ("8: missing model at mainstay denied", case_08_missing_model_at_mainstay_denied),
    ("9: explorer/advisor workspace share denied", case_09_readonly_workspace_share_denied),
    ("10: advisor fork, mainstay neon dials, and empty Gemini cell fixture", case_10_advisor_fork_mainstay_neon_and_empty_cell_denied),
    ("11: worker and explorer crux with neon/carbon allowed", case_11_worker_and_explorer_crux_with_neon_and_carbon),
    ("12: crux missing basis denied with legal dials", case_12_crux_missing_basis_denied_with_legal_dials),
    ("13: GPT and Orchestrator models on tiered swarm denied", case_13_gpt_and_orchestrator_models_on_tiered_swarm_denied),
    ("14: dial outside cell denied", case_14_dial_outside_cell_denied),
    ("15: Orchestrator sessions require workspace-isolated workers", case_15_orchestrator_sessions_require_isolated_workers),
    ("16: same-model via transcript_full fallback", case_16_same_model_from_transcript_full),
    ("17: same-model on explorer denied", case_17_same_model_on_explorer_denied),
    ("18: swarm model action denied for role-pool members", case_18_swarm_model_action_rules),
    ("19: post_message housekeeping, unrouted @worker, and missing same-model session", case_19_post_message_housekeeping_and_missing_route),
    ("20: post_message transcript target dial + Orchestrator isolation + MCP prefix", case_20_post_message_transcript_consistency_and_mcp_prefix),
    ("21: JSON string args allowed and missing profile denied", case_21_json_encoded_args_and_unparseable_profile),
    ("22: hooks.json cross-platform command, UTF-8 stdin under ASCII locale, and fail-open", case_22_hooks_json_cross_platform_command_and_utf8),
]


def main():
    passed = 0
    failed = 0
    for desc, fn in CASES:
        try:
            fn()
            print("PASS  %s" % desc)
            passed += 1
        except AssertionError as exc:
            print("FAIL  %s — %s" % (desc, exc))
            failed += 1
        except Exception as exc:
            print("FAIL  %s — unexpected %s: %s" % (desc, type(exc).__name__, exc))
            failed += 1
    total = passed + failed
    print("%d/%d passed, %d failed" % (passed, total, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
