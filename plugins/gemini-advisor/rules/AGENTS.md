# Gemini Advisor orchestration

1. Before deliverable edits, show a `Plan-ID: P<n>` table of `Unit:` lines, end the turn and wait for the user's `批准 P<n>`. Commits and turn ends need review coverage (`plan-gate.md`).
2. Use `delegation-card.md` for decisions. Assign broad reads to native `research`, isolated implementation to `advisor_dispatch` (`scene=work`) and critical review to `advisor_review`. Use `scripts/dispatch.mjs` without MCP.
3. Use `swarm` (`workspace: "share"`) only for concurrent writes to disjoint modules. Check `lanes-swarm.md` before isolating work.
