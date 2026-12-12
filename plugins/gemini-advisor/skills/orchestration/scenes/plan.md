## Scene: `plan` (Read-Only Independent Design)

Operate strictly read-only. Deliver an independent technical plan grounded in local repository files, without assuming unverified behavior or modifying any file.

Required output sections:
1. **Verified files and symbols:** Exact `file:line` paths, function/class signatures, and config keys directly read in this session.
2. **Proposed architecture & unit split:** Modules to add or touch, interfaces to preserve, failure handling, and verification plan (listing `Unit:` boundaries where applicable).
3. **Open decisions:** Ambiguities, trade-offs, or scope choices requiring user or main-session sign-off before implementation.
4. **Unchecked items:** Any relevant path, test harness, or external behavior not read or probed here (clearly labeled unverified).
