# route

Hands a task to another model (GPT through the Codex command line, or Claude as an outsider through the Claude command line) and brings its answer back as one JSON object. By model name or by a role from a model map. Python standard library only.

- How an agent uses it: `SKILL.md`. Input and output: the contract at the top of `route.py`. From Codex: `codex.md`.
- Providers are optional: without Codex installed, Claude calls still work, and a GPT call reports `unavailable` (with the role's backup when called by role).
- The guard hook `guard_hook.py` (a Claude Code PreToolUse hook) refuses direct starts of the Codex and Claude command lines, so every run goes through route and is recorded.
  For a spike that must test Claude Code itself, the owner can name one folder in `ROUTE_GUARD_SPIKE_DIR`, inside which a headless Claude run passes. SKILL.md (Spike exception) says how.
- Tests: `python -m unittest discover -s tests`, against a stand-in that replays recorded output; no model is called.

**What leaves the machine:** the brief, and whatever the receiver reads in the project folder (nothing with `--blind`), go to the provider you named, on your own Codex or Claude login; the receiver's web searches and page fetches go to the web. Run records stay local.

**Capabilities:** on by default for every provider: reading the project, web search and fetch, code inside the provider's sandbox (a Claude receiver gets no shell yet, as its sandbox cannot be switched on from route; the result's `not_given` says so). Off unless the call asks: writing (only in a git worktree) and connectors (each MCP server named). **Residual risk:** text in a reviewed repository could steer the receiver to put something it read into a web search query or a fetched address. `--blind` keeps the project out of the receiver's context, but it is no wall: a GPT receiver keeps its read-only sandbox, which can read files elsewhere on the disk when the brief points there. What must not leave the machine does not go to route at all.
