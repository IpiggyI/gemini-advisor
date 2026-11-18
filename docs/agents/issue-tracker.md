# Issue tracker: Local Markdown

Issues and specs for this repo live as markdown files in `.scratch/`. The directory is tracked in git — it is deliberately **not** in `.gitignore`, unlike `.memory/` and `.gemini-advisor/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The spec is `.scratch/<feature-slug>/spec.md`
- Implementation issues are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01` — never a single combined tickets file
- Triage state is recorded as a `Status:` line near the top of each issue file (see `triage-labels.md` for the role strings)
- Comments and conversation history append to the bottom of the file under a `## Comments` heading
- Batch checks are recorded once per feature, under a `## Batch checks` heading in its spec or closing ticket

## Batch checks

A delivery contract carries only the checks scoped to its own change. A wide check is a batch check (`CONTEXT.md`, "批次验收"): the full suite, a render or browser check, an end-to-end suite, a full build or package, a check that shares costly setup (a service, browser, device or build) with other contracts' checks, and the main agent's own render or manual checks. Each batch check runs once, after the contracts it covers land and are accepted, and holds back only the work that needs its result. A batch check has no mechanical keeper — the receipt gate does not see it and no runner records it — so the task artifact is where it lives.

Name each batch check once under `## Batch checks` in the feature's spec or closing ticket when the batch is planned, with the contracts it covers, its executor and its timing, and record its result there when it runs: passed, failed or pending, with its output or the path to it. A feature with a failed or pending batch check, one left unrun by an early stop included, is not done unless the user waives it.

## Relationship to `.memory/`

`.memory/` is the `mem` skill's surface — a gitignored, machine-local record of completed work (`.memory/tasks/<month>/<slug>/` holding `task.json`, `prd.md`, `what.md`, `investigation.md`). It is **not** the issue tracker: it is untracked, so a fresh clone has none of it, and it records work retrospectively rather than queueing it.

Keep the two separate: `.scratch/` queues work, `.memory/tasks/` archives it.
