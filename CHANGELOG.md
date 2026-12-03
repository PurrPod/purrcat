# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **API field semantics**: every request-body field in `src/server/api` now carries `Field(description=...)`, so `GET /openapi.json` and the generated docs explain each parameter; a new L3 contract test fails when a request field lacks a description.
- **Unified executor dispatch**: `Task` dispatches by `executor` + `worker_kind` — a graph (`worker-team`, multi-agent) or an `enable: worker` agentloop (`worker`, single agent); agentloops are synthesized into a fixed single-node graph in memory (never written to `GRAPHS_DIR`) and listed together with graphs via `Task(action="list_workers")` and `GET /api/workers`.
- **Worker agentloops**: AgentLoop YAML accepts `enable` (`main` / `worker`, single or list; default `main`) and `model`; only `main` loops appear in the chat paradigm list, and worker loops can be resumed from the `meta.json` graph snapshot without depending on graph files.
- **`default_worker` agentloop**: the built-in `default` graph is replaced by the `enable: worker` agentloop `default_worker`, which keeps the spec-optional workflow; omitting `executor` dispatches to it.
- **Visual acceptance worker**: built-in `visual_worker` (seeded into `~/.purrcat/paradigms/`) uses the `mcp_info` hook to load chrome-devtools tool names, then inspects real pages at desktop / 600px / 375px widths and reports layout, overflow, console and interaction issues.
- **Hook skill/MCP injection modes**: `skill_info` and the new `mcp_info` accept `type: info` (skill descriptions / MCP tool names) or `type: full` (whole `SKILL.md` / tool descriptions plus parameter schemas); omitted `type` keeps the old description-only behavior.
- **Compaction history archive**: every memory compaction moves the full window into `<session>/archives/`, and the history API concatenates archives, a `context.compacted` marker and the current window so the chat keeps showing pre-compaction messages while the model only sees the compacted window.
- **Context budget alias**: `@BUDGET` expands to the current context usage (`38% of 500k`) and the default paradigm injects it every 10 loop rounds.
- **Memo context actions**: `Memo(action="compact")` enters the existing summary loop to rebuild the system prompt and keep only the handoff summary; `Memo(action="get_budget")` returns the `@BUDGET` text.
- **Project doc repository**: creating a project now seeds `agent_vm/project_memory/<id>/` with `README.md`, `docs/` and `notes/`, initialized as a git repo with an initial commit; new sessions in that project receive the repo path plus `git log` / `git diff` handoff guidance.
- **Task elapsed API**: `GET /api/tasks/{id}/elapsed` returns task wall-clock time (live while running, accumulated after finishing), and checkpoint directory names sanitize Windows-reserved characters.
- **Task dispatch source**: every background task records who dispatched it (`user` / `ui:<plugin_id>` / `agent` / `sensor` / `evolve` / `system`) in `meta.json`, and `GET /api/tasks` returns it as `source`; UI plugins pass `plugin_id` to `POST /api/tasks/run`.
- **Built-in skills**: `purrcat-genui` lives in `src/utils/builtin_skills/` and is copied into `~/.purrcat/skills/` at startup when missing, leaving existing user copies untouched.
- **GenUI chart & view upgrades**: `Chart` bars spring between data frames and line/area charts zoom to a `RangeSlider`-driven slice; new `ComboChart` (dual-axis bars + line) and `CandleChart` (OHLC candles + MA); new `RangeSlider` (two-handle brush with live state writes), `Tabs` and `Stat`; `SegmentedControl` gains a sliding pill and a `plain` variant.
- **`StatCard` metric card**: new GenUI component wraps one `Stat` in an outline card with a fixed `md` size, so a row of KPIs has visible card surfaces and uniform typography; the skill recommends `Grid([StatCard(...)], n)` for independent metrics.
- **Inline GenUI widgets**: assistant messages accept `genui-inline` / `openui-inline` fenced blocks and mount them in place inside the text flow, so small components can be scattered through a reply without a `.genui` file or a standalone card; `Carousel` item widths now accept CSS lengths and clamp to the container.
- **GenUI generation guidance**: the built-in skill now tells the agent to send DSL directly without browser/preview verification, prefers `.genui` files for large views, reserves `genui-inline` for small in-flow widgets, wraps 2–4 `Stat`s in a soft `Card`, and hides Markdown-equivalent component docs (`Title`/`Text`/`Table`/`List`/… ) from the agent so GenUI is only used for charts, metrics, inputs, maps, and interactions. Rendering support for those components remains for external OpenUI.
- **GenUI horizontal layout guidance**: the skill now documents `Grid` as the default for 2–4 equal-width items/cards (with `minWidth` auto-collapse), clarifies that `Row`/`Col`'s second argument is gap rather than columns, and adds a side-by-side card example.
- **UI plugin guide**: `KernelUpgrade` copies an authoring guide into the generated plugin's `guide/` for `create` and `upgrade`; `SKILL.md` indexes per-module references (session / config / files / container / plugin / browser / events) so the Agent reads only what the feature needs, and the old inline guide generator is gone.
- **Sensor / MCP authoring guides**: `KernelUpgrade` now ships a progressive-disclosure skill into the sandbox `guide/` for `sensor` and `mcp` create/upgrade (`SKILL.md` + per-topic `references/`, plus MCP `templates/`); the inline `GUIDE.md` generators are gone, and MCP `evaluation.py` / `evals.json` are read from those templates.
- **AgentLoop / Graph authoring guides**: `KernelUpgrade` now ships the same progressive-disclosure skill into the sandbox `guide/` for `agentloop` and `graph` create/upgrade; the inline `GUIDE.md` generators are gone and the validator is still copied as `evals/validate.py`.
- **Chat provenance**: `chat.send` / `chat.sendBatch` now carry a host-derived `source: "ui:<plugin_id>"`; events keep `type: "user"` so input hooks still run, and the history view shows the `ui:<plugin_id>` tag (task dispatch already used the same prefix). Sensor prompts now carry `source: "sensor:<name>"` while keeping the `[name]` text prefix for the Agent.
- **App notice dialog**: any UI plugin can raise a host-level modal via `dialog.message` (`title` / `description` / `options`), which returns the selected option id and broadcasts `host.nativeCover` while open.
- **Default paradigm reset**: `POST /api/paradigms/reset` restores the shipped default `default.yaml`; the Agent Loop page shows a "恢复默认" button on the default file only.
- **Hook search routes**: the `search` action accepts `limit` (1–15 per route), `min_score` (confidence cutoff, default 0.30) and `route: all`, which searches `local` and `memory` in parallel and injects the merged result.
- **Search confidence filter**: `skill` / `mcp` / `local` results below `min_score` (default 0.30) are dropped by both the `Search` tool and the hook; the `memory` route uses the same threshold to filter event fusion scores, experience similarity and graph confidence; `web` results carry no similarity score and are left untouched.
- **Memory score display**: fused event hits now show their normalized relevance (`[0.98] …`) alongside the timestamp, matching the experience section.
- **Builtin skill_eval graph**: `skill_eval` now ships in `src/harness/graph_templates/` next to `default` and is kept byte-for-byte in sync at startup; both builtin graphs are rejected by the factory, canvas saves and market uninstall, and the canvas marks them read-only. Its worker/judge personas now go through `on_build_system_prompt`, and the obsolete `role` card wiring was dropped.
- **Vector index rebuild**: collections record their `embedding_model`; `scripts/reindex_memory.py`, `POST /api/config/memory/reindex` and a memory settings button rebuild all vectors, and stale 11.18-era vectors are flagged in the health check until rebuilt.
- **Startup embedding check**: the backend only auto-downloads when the model directory is missing or empty; an older model is left untouched and reported as "outdated" instead of being silently replaced.
- **Embedding model update**: the memory settings page can update an outdated model; the update downloads into a staging directory, swaps it atomically, then rebuilds all vectors in a background job whose button stays disabled across refreshes, and an interrupted run is reported and retryable.
- **Event recall rejection**: event search rejects a whole query when its top-1 cosine is below 0.80 (e5-calibrated) instead of filtering each candidate, keeping secondary matches and BM25 hits for matching queries.
- **Portable installer**: the setup app now installs the prebuilt desktop build from a bundled `payload.7z`, registers the `purrcat` command, shortcuts and an Apps & features entry, then guides through embedding-model download, LLM configuration and runtime dependency checks.
- **Deploy CLI**: `main.py --check-deps` / `--deploy <item>` reuse the deploy probe and installers for the installer, emitting a line-based `@@{json}` protocol with streamed logs.
- **Uninstaller**: `PurrCat.exe --uninstall` removes shortcuts, the `purrcat` command, the registry entry and the install folder, with optional deletion of the embedding model and `~/.purrcat`.
- **Installer build pipeline**: `npm run dist:installer` rebuilds the backend, desktop build, payload archive and portable setup exe, asserting that `ui/web-minimal` and the ten builtin plugins are present.
- **File manager panel**: a builtin file panel with a VS Code-style activity bar switching between a colorful grid "file manager" and a collapsible explorer tree, lazy-loading with chunked rendering, tabbed independent preview/editing (text, code, Markdown and HTML can be saved), and drag-to-chat file references; the explorer starts empty with an "open folder" action, and local file links from chat only open the preview without touching the tree.
- **Office preview**: `GET /api/filesystem/office-pdf` converts `doc/docx/xls/xlsx/ppt/pptx` with a locally installed LibreOffice or, on Windows, the installed Word/Excel/PowerPoint via COM (never bundled) and serves the PDF to Chromium's viewer; when no engine is found the panel falls back to MarkItDown Markdown.
- **Composer draft**: the chat input mirrors its unsent text into `localStorage`, so refreshing the page or switching between sessions keeps the draft; it is cleared only after a successful send.

### Changed

- **Plugin manager offline / deletes**: removed the built-in 「插件市场」 panel; formal-library deletes now send the correct `{name}` payload, and the `default` graph is no longer treated as builtin.
- **Merge hot reload**: Skill merges now rebuild the in-memory index and vectors immediately; merge responses for all types state that no backend restart is needed (AgentLoop applies to new sessions, UI plugins need a page refresh).
- **Default agent loop**: system prompt now injects `@MEMO5` (last 5 short-term memo entries plus the 5 most recent long-term events) instead of only 5 short-term entries; `on_loop_start` carries the task kickoff hint; the Memo check prompt asks for timely project-memory cleanup; the automatic “未满足结束循环条件，已自动打回” message is no longer injected on retry.
- **Memo list append**: `Memo.add(type="short_term", content=[...])` now stores the whole list in one memo.json entry, and `@MEMO` flattens list entries into bullet lines.
- **Memo event cache**: `Memo.add(type="event")` now also appends the event to the 30-entry `memo.json` cache (main loop and DAG alike), so `@MEMO` injects cached events directly and only falls back to the event store when the cache has none.
- **Default agent loop dedup**: removed the duplicated “任务开始前应当检索记忆…” hint from `on_input_received`; it stays once in `on_loop_start`.
- **Default paradigm locked**: `default.yaml` is system-maintained — startup overwrites it when it differs from `src/agent/system_rules/default.yaml`, the save API and Agent Loop editor refuse edits, and the evolution factory rejects create/upgrade/merge for `default`.
- **Pinned AgentLoop**: the chat AgentLoop menu shows a pin icon on hover; pinning one loop stores it in `~/.purrcat/paradigms/.pinned` and new sessions prefer it over the default paradigm.
- **Bash Docker errors**: Docker not installed/running now reports “检测到Docker沙盒没启动，请提醒用户安装或启动桌面版Docker”; missing image/container reports “检测到镜像/沙盒容器不存在，请提醒用户部署沙盒”.
- **MCP test stages**: MCP tests now run l0 config/structure → l1 tool registration and execution → l2 intent retrieval strictly serially, writing `l0.json` / `l1.json` / `l2.json` per iteration; the MCP detail page switches between the three stage reports like skill.
- **Report layout**: stage switchers sit on the right, report meta cells keep left padding, and pass/fail badges stay intrinsic-width and right-aligned instead of stretching across the row.
- **Plugin manager**: the built-in evolve panel is renamed to 「插件管理」 with the name shown at the top of its sidebar and a refresh button that re-reads sandboxes and the current formal list.
- **MCP guide and trigger severity**: the MCP `SKILL.md` now keeps only tool-development content, moves interactive cards to the optional `references/mcp-apps.md`, and MCP blind tests mark a fired negative trigger as `warn` instead of `fail`; only a missed positive trigger stays an error.
- **MCP merge description**: sandbox `mcp_config.json` now carries a `description` field; merging preserves it in the global config and the settings card displays it, without participating in the process fingerprint.
- **MCP SDK v2 upgrade**: the MCP factory now scaffolds `MCPServer` (MCP Python SDK v2 / protocol 2026-07-28) with Python 3.11+, `mcp[cli]>=2`, and protocol-level `Client(mcp)` self-tests instead of `_tool_manager`; the guide documents stateless requests, `server/discover`, `ToolError`, structured output, tool naming, and a v1→v2 migration path, and the sandbox images move to Python 3.11.
- **Skill serial test pipeline**: skill tests now run l0 `SKILL.md` checks → l1 trigger tests → l3 skill-eval strictly serially and stop on the first failure; iterations live under `evals/iterations/iteration-N/` and contain `l0.json` / `l1.json` / `l3.json` instead of HTML reports, merge with the skill, and build goals move from `GOAL.md` to `evals/trace_to_skill.json`.
- **skill_eval three-agent graph**: l3 now pre-checks Docker; the runner extracts the executor trace into `iteration-N/trace.md` and copies the raw snapshot as `executor_memory.jsonl`, a skill-content reviewer writes `skill_review.json`, a judge writes `judge_result.json` into the same iteration, `iteration` is a graph input used to compose prompts and paths, `evals[].remark` hints are passed through, and every agent verifies its deliverable via `file_operation` before exiting.
- **Evolve skill detail**: the in-progress skill page now lists test-record cards with pass/fail icons, starts a new test from a plus button with a confirm dialog, and shows l0/l1/l3 segmented report tabs that render the backend stage JSON as the Swiss-style HTML report; the sandbox reveal button was removed for skills.
- **l3 live node view**: while a blind eval is running, the l3 tab shows the three agent nodes with RUN/DONE/ERR/KILL badges and polls live; clicking a node opens the background-task panel on that task. Report layout is now responsive to narrow frames.
- **Per-node task stats**: tasks now keep token, wall-time, and run counts per node (`node_stats`, persisted in `state.json`); skill-eval cases report only the executor node's usage instead of the whole graph.
- **l1 trigger gate**: l1 now fails only when a positive trigger case is not awakened; a negative case that fires is recorded as `warn` (visible in the report) and no longer blocks l3.
- **Default paradigm input hook**: the forced `search(route="memory")` on every user input is replaced by a short prompt asking the model to check prior experience and local tools before starting; the system prompt now injects the `purrcat-genui` skill name and description plus chrome-devtools MCP tool names.
- **AgentLoop validation**: `@TASKSPACE` is now an error when `enable` includes `main` (or is omitted); check actions are always validated against `failed_prompt`.
- **Hook success prompts**: `file_operation` only injects `failed_prompt` on failure and no longer accepts a success prompt; `keyword_check` and `tool_use_check` still honor `successed_prompt`, while `command_run` injects nothing.
- **Simplified check semantics**: the `expect` field is removed—checks always expect success and use `failed_prompt`; `tool_use_check` on `on_tools_executed` is the exception and only injects the usage prompt.
- **Check `max_count`**: only check actions on `on_loop_end` accept `max_count` (default 1); after that many failed checks in one turn, the check stops blocking, and the validator warns when `max_count` appears in any other stage.
- **Tool-use check by stage**: `tool_use_check` now takes different parameters per stage—`on_tools_executed` only injects `successed_prompt` (the usage hint) and silently passes when nothing matched, while `on_loop_end` only takes `failed_prompt` plus `max_count`; the editor hides the inapplicable fields and the validator warns when they are set.
- **Command run via terminal**: `command_run` now writes `command` + `args` into the shared persistent terminal session instead of running `subprocess` itself; it no longer captures output or injects success/failure prompts, and `return_log` / `failed_prompt` / `successed_prompt` / `max_count` were removed from the editor and warned by the validator.
- **File manager terminal**: the file manager plugin ships an xterm.js terminal tab that attaches to the backend's persistent PTY session (`/api/terminal/ws?session=main`), replaying history and reconnecting on drop; agent `command_run` calls and manual input share the same shell.
- **Tool-use feedback**: when a `tool_use_check` matches and no `successed_prompt` is set, it now injects `已检测到工具调用：<name>` (and mentions matched parameter conditions), so `on_tools_executed` checks no longer pass silently.
- **AgentLoop stage rename**: `on_tool_calling` is renamed to `on_tools_executed` and documented as "after this batch of tools executes"; the old name is still accepted at runtime (merged into the new stage) and the validator warns.
- **AgentLoop timing options**: the hook `delay` and `interval` options are now mutually exclusive—`delay` runs once after the given rounds, `interval` repeats; setting both is a validation error.
- **AgentLoop retry default**: `loop_end_max_retry` now defaults to 1 and must be `>= 0`; a negative value is a validation error.
- **AgentLoop reference validation**: the validator now recognizes the runtime-only `@MEMO` / `@MEMO<n>` and `@BUDGET` references instead of flagging them as unknown.
- **AgentLoop editor**: the default file item now exposes a "恢复默认" action directly in the list, and the special-reference help covers every runtime alias (`@MEMO` / `@MEMO<n>`, `@PLAN`, `@BUDGET`, `@TASKSPACE` included).
- **Default AgentLoop filename**: the shipped default template and `~/.purrcat/paradigms/PARADIGM.yaml` are renamed to `default.yaml`; the old file is migrated in place once, old `paradigm` session bindings resolve to `default`, and `POST /api/paradigms/reset` restores `default.yaml`.
- **Compaction summary persistence**: the handoff summary is written to the global memo only after the new system prompt is built, so memo injection does not duplicate the summary kept in history; the handoff prompt now also requires verbatim key user requirements and the original session goal.
- **Branch dispatch budget guard**: `BrainStorm(action="create")` is rejected when context usage exceeds 75%, telling the agent to run `Memo(action="compact")` before dispatching branches.
- **Project prompt rebuild**: the project doc-repository block is now part of `_build_system_prompt`, so it survives memory compaction and any prompt rebuild instead of being appended only when the session is created.
- **Session project immutability**: sessions keep the project they were created in; dragging between projects and the `session.moveToProject` action / `PUT /api/sessions/{id}/project` route are removed.
- **Installer flow**: source-mode installation (`install.ps1`, git/uv/npm) is replaced by payload extraction; the wizard is now language → install/data folders → install → embedding model → model config → runtime checks → finish.

- **Single paradigm template**: the default AgentLoop template now lives only in `src/agent/system_rules/default.yaml` and is read by both first-run seeding and the read fallback, removing the duplicated literal; the now-redundant `exist_check @RULES` step was dropped.
- **Managed default graph**: the built-in `default` graph is compared byte-for-byte at startup and restored from `src/harness/graph_templates/default/graph.json` when missing or modified; saving, deleting or evolving it is rejected and the canvas shows a read-only badge.
- **Event ranking**: hybrid event search now keeps the weighted RRF order (vector 0.5 / BM25 0.5, `k=10`) instead of re-sorting by cosine; the even split matches the generic BEIR scores of the previous vector-heavy tuning while ranking the Agent memory corpus better; returned scores remain cosine, and the default rejection gate uses the best candidate cosine.
- **Single description field**: plugin manifests use one `description`; `description-zh` / `description-en` / `desc-zh` and their upload-validation requirements are removed. The market no longer promises automatic dependency installation, while `dependency` stays available for the host.

### Removed

- **Pure passthrough UI actions**: removed `chat.interrupt`, `projects.list`, `requests.list` and `ref.graphs` from the host action bus; plugins now call `POST /api/chat/interrupt`, `GET /api/projects`, `GET /api/requests` and `GET /api/graphs` directly.
- **Built-in `default` graph**: removed `graph_templates/default` and its seeding; `BUILTIN_GRAPH_NAMES` now only contains `skill_eval`, and its template seeding / read-only guard are unchanged.
- **Project `MEMORY.md`**: project memory files, their legacy `PROJECT.md` migration and the filesystem permission special-case are removed in favor of the per-project git doc repository.
- **Timer service**: removed `src/timer/`, the `/api/timer` routes, its startup lifecycle hook and the `timer` task source; background tasks no longer support scheduled dispatch.
- **Heartbeat**: removed `src/agent/heartbeat.py`, the `/api/tools/heartbeat` endpoints, `heartbeat.json` seeding, the `GOAL.md` file and the self-host panel in the chat reference picker; the note plugin now schedules its own reminders in the page and stops when the panel is closed.
- **`@INFO` reference**: dropped the `@INFO` hook alias, the `~/.purrcat/core/info.json` seeding, `GET /api/config/info`, and the sub-agent skills/workshops block — the leftover of the retired user-info feature.
- **AgentLoop top-level `path`**: the `path` field is removed from the AgentLoop YAML; workspace paths come from the session, and the validator warns when the field is present.
- **`command_on` action**: removed the `command_on` hook action; `command_run` (with `command` + `args`) is the only way to run commands.
- **MCP `structuredContent` fallback cards**: tool messages no longer persist or render `mcp_data`; only tools exposing a `ui://` resource render an MCP App, so raw JSON/table result cards are gone.
- **Legacy experience library and cognitive graph**: removed the unused `/api/memory/experiences`, `/api/memory/graph`, `/api/memory/markdown` and `/api/memory/graph/relation` routes, along with `ExperienceEngine` / `GraphEngine` / `EventEngine`, `RAGSearchTool`, the memory worker, graph visualisation and the v2 migration script; reindex, cleanup, reconcile, health and stats now operate only on `memory.db` events plus their vectors.

### Fixed

- **Plugin manager deletes**: formal-library delete requests now send `{name}` directly instead of wrapping it in `data`, which made every skill / MCP / sensor / graph uninstall fail validation. The legacy `default` graph is no longer treated as builtin, so it shows a delete action and can be removed; only the seeded `skill_eval` graph stays protected.
- **GenUI Chinese object keys**: the DSL tokenizer now accepts CJK identifiers, so `{名称: ...}` parses without quotes; quoted keys remain equivalent.
- **GenUI segmented control wrapping**: `SegmentedControl` labels no longer wrap inside a pill; narrow containers scroll horizontally or wrap the whole control, and `Row` can opt into wrapping.
- **GenUI map marker tips**: clicking a marker (dot or label) now selects it and renders the marker's `description` in a detail card under the map, instead of only writing the bound variable; the redundant `N 个地点 · 已连线` footer was removed.
- **GenUI badge sizing**: `Badge` now sizes to its text (`fit-content`) instead of stretching into a full-width bar inside `Col`, so category tags stay tight and align with the surrounding text; badges inside `Flashcard` follow its centered layout.
- **GenUI chart interaction**: `Chart`, `ComboChart` and `CandleChart` show a hover guide with a value tooltip; pie and donut slices highlight on hover with category, value and share; the mouse wheel zooms the visible window, writing back to the optional `$lo` / `$hi` bindings so a linked `RangeSlider` follows in both directions.
- **GenUI table alignment**: numeric cells now share the header's left edge (with tabular figures) instead of floating to the far right of wide columns.
- **GenUI confetti motion**: `Celebration` pieces get random size, shape, drift, spin and 3D flip over a gravity-like multi-step path, replacing the uniform vertical fall.
- **GenUI skill references**: `purrcat-genui` keeps `SKILL.md` as a short index and moves layout, input, chart, drawing, function and example details into `references/*.md`; Markdown-equivalent components (Text / Title / List / Table / Code / Math) are documented again.
- **MCP sandbox listing**: the plugin manager now recognizes both `mcp_config.json` and the legacy root-level `mcp_server_config.json` (or an `app.py` + `server.py` pair), so older sandboxes are listed again instead of only the newest one.
- **Deleted graph tasks**: a task created for a missing graph now ends in `error` instead of silently completing with no nodes; Note cards reset to `- TODO` drop their stale run record so they can be scheduled and re-dispatched again.
- **Vector rebuild correctness**: the rebuild script no longer drops every event (`event_id` is mapped to the batch key), no longer deadlocks on the non-reentrant lock, and writes the model tag without resending `hnsw:*` index settings that Chroma refuses to modify.
- **File preview links**: clicking a local file link while the file panel is already open no longer blanks the preview — the host stops re-running the container mount chain when it is already visible, posts to the validated frame instead of a possibly stale broadcast list, and the plugin restores the last file through `sessionStorage` if the host remounts it mid-open.
- **File explorer shell**: icons are drawn as standalone colored glyphs instead of sitting on a white tile; the explorer holds a single project at a time (opening another folder closes the previous root); the side-panel resizer uses pointer capture so dragging no longer stalls when the cursor leaves the iframe; and switching to the browser tab explicitly hides its native view so the file preview is no longer covered.
- **Web search results**: Bing serves its CN "domestic" index to direct connections, which collapses multi-entity queries into first-term hits (`langgraph 和 crewai 区别` returned only LangGraph pages); the same query over a foreign egress returns the international index with normal comparison articles. The tool now requests direct first and, when a query-term coverage score drops below 0.5, retries through the local proxy (`PURRCAT_SEARCH_PROXY` / `HTTPS_PROXY` / Windows proxy settings / common local ports). `ck/a` redirect links are decoded to real URLs.

### Removed

- **Command node**: the `command` graph node was removed because its cross-platform behavior was unreliable; use an `agent_loop` node to run commands instead.
- **Cron tool**: the cron tool, its config/API, the system-clock sensor and the task-page trigger were removed; use the Note timeline for alarms.

## [1.1.1]

A follow-up to 1.1.0 with project workspaces, sidebar and chat-header improvements, a graphical installer, a local rendered-fetch path, and a deep internal refactor: the backend packages are split into focused modules, and the HTTP API reference is now generated from the FastAPI schema instead of being maintained by hand.

**English**

### Added

- **Projects**: a project store with REST API and session ownership, sidebar project groups with a quick bar, search and draft naming, and agent access to project memory files.
- **Chat header and rail**: recent-session switcher, new-session/branch toggles, scrollable dropdowns, the session title above its history, rail icons grouped by slot area with settings pinned at the bottom, and switching fixed slot plugins from the rail menu.
- **Pending-request todo list** in the sessions sidebar.
- **Composer file input**: paste or drop files as quotes.
- **Settings**: forms rendered from sensor field definitions, and `settings.open` can target a specific tab.
- **Vision history**: attachment paths are kept in session history and restored to base64 when a message is resent.
- **BrainStorm plans** are persisted per session and can be referenced with `@PLAN`.
- **Plugin backend lifecycle** can be managed from panel tabs.
- **Graphical installer** for desktop installs.
- **Local fetch**: SPA pages are rendered in a hidden Electron window and the rendered DOM is preferred, with plain HTTP as fallback.
- **Developer workflow**: typed host modules built by esbuild, development guides and CONTRIBUTING, a layered L0/L1/L3 pytest suite wired into CI, and an API reference generated from the FastAPI schema (`docs/api/openapi.json|md`) with a CI drift check.

### Changed

- TUI removed; the app runs headless only, and leftover TUI/app-config code was dropped.
- OCR replaced by RapidOCR; vision models are used without an OCR fallback; embeddings run on ONNX Runtime; fetch uses `curl_cffi` with Playwright limited to development.
- UI polish: unified palette and panel chrome, flatter session rows, proportional file preview, wrapped code blocks and tables, and a composer that stays fixed while the reference panel is open.
- Memory compression now shares one prompt and fallback between main and sub agents, and the injected header is 【历史记忆总结】.
- Internal: `utils`, `model`, `sensor`, `memory`, `tool`, `agent`, `harness`, `evolve` and `server` were split into focused modules with shared JSON/JSONL read and atomic-write helpers, an injectable ChatModel seam, and tool-registry contract tests.

### Fixed

- Branch sessions are named after their source session.
- Native browser views are cleared when the host page reloads.
- Cron writes `cron.json` atomically and tracks fire timestamps.
- Hook path mapping for references resolved into the sandbox.
- Copying raw markdown and distinguishing missing-file preview errors.
- Opening the reference panel no longer pushes the composer.
- Context-token tooltip stays inside the panel; long code blocks and tables wrap instead of overflowing.
- Built-in browser keeps chrome-devtools navigation inside the browser.
- The sandbox is no longer queried on exit when the host never created it.
- Circular import between utils, harness and model; platform-specific tests now pass on Linux CI.

---

**中文**

### 新增

- **项目**：新增项目存储与 REST API、会话归属，侧边栏支持项目分组、快捷栏、搜索与草稿命名，Agent 可读写项目记忆文件。
- **聊天头部与侧栏**：最近会话切换器、新建会话/分支开关、可内部滚动的下拉菜单、历史记录上方的会话标题；侧栏图标按 slot 区域分组并把设置固定在底部，可通过区域菜单切换固定位置的插件。
- **待审批 todo 列表**：展示在会话侧边栏。
- **输入框文件**：支持粘贴或拖拽文件为引用。
- **设置**：按 sensor 字段定义渲染配置表单，`settings.open` 可定位到指定标签页。
- **视觉附件历史**：附件路径写入会话历史，重发时还原为 base64。
- **BrainStorm 计划**按会话持久化，并支持 `@PLAN` 引用。
- **插件后端生命周期**可在面板标签页内管理。
- **图形化安装器**。
- **本地抓取**：在隐藏的 Electron 窗口中渲染 SPA 页面并优先使用渲染后的 DOM，HTTP 作为回退。
- **开发流程**：宿主拆分为 esbuild 构建的强类型模块，补充开发指南与 CONTRIBUTING，接入 L0/L1/L3 分层 pytest 与 CI 门禁，API 参考改由 FastAPI schema 生成（`docs/api/openapi.json|md`）并在 CI 校验漂移。

### 变更

- 移除 TUI，仅以 headless 模式运行，并清理遗留的 TUI 与应用配置代码。
- OCR 改用 RapidOCR；视觉模型不再回退 OCR；向量改由 ONNX Runtime 推理；抓取改用 `curl_cffi`，Playwright 仅开发期使用。
- UI 细节：统一配色与面板外框、更扁平的会话行、按比例的预览弹窗、代码块与表格自动换行，参考面板展开时输入框保持固定。
- 记忆压缩的主/子 Agent 共用同一提示词与兜底文案，注入标题改为【历史记忆总结】。
- 内部：`utils`、`model`、`sensor`、`memory`、`tool`、`agent`、`harness`、`evolve`、`server` 拆分为职责单一的模块，合并 JSON/JSONL 读取与原子写入实现，新增可注入的 ChatModel 接缝与工具注册表契约测试。

### 修复

- 分支会话按来源会话命名。
- 宿主页面刷新时清理原生浏览器视图。
- cron 原子写入 `cron.json` 并记录触发时间。
- 引用解析到沙盒路径时的 hook 路径映射。
- 复制原始 Markdown，并区分文件缺失的预览错误。
- 打开参考面板不再挤压输入框。
- 上下文 token 提示框保持在面板内；长代码块与表格换行不再溢出。
- 内置浏览器将 chrome-devtools 跳转限制在浏览器内。
- 宿主从未创建沙盒时，退出不再查询 Docker。
- 修复 utils、harness、model 之间的循环导入；平台相关测试在 Linux CI 上通过。

## [1.1.0]

First stable release. Since 1.0.0-beta.4 this version reworks the front-end delivery model, the workflow engine and the tool set, and adds evolution factories for agent loops and graphs, sensor operations, and sandbox disk maintenance.

**English**

### Added

- **UI plugin system (`ui-plugin`)**: a new plugin type that lets developers fully customize the style and behavior of front-end panel views. Ships with a hot-swappable subprocess plugin runtime, a dedicated plugin market with automatic dependency install, plugin root/dependency/origin metadata, and the `create_ui_plugin` KernelUpgrade capability with an authoring guide.
- **Minimal UI with built-in plugins**: the app now runs on minimal UI mode and bundles the essential built-in plugins — session/history, sessions & pending approvals, task, memory graph, built-in browser, market, evolve factory, and background. User can build a efficient channel that is uniquely themselves.
- **Developer documentation**: a modular server API reference (`docs/api/*`) and plugin development guides (`docs/plugins`: graph / agentloop / sensor / ui-plugin), with CI validating that the docs stay in sync with the server routes.
- **AgentLoop and Graph evolution factories**: create, edit, and validate agent loops and workflows from the Evolve panel — sandbox category selector, editable graph canvas, in-panel save, host-side validation, and deletion of sandboxes that are no longer needed. The factories are also reachable from the KernelUpgrade and Request tools.
- **Sensor operations**: runtime status with stop/restart controls, a purge action that removes the deployed script, per-sensor icons, and a config refresh button in minimal UI.
- **Sandbox disk maintenance**: the Deploy panel now reports the Docker data disk (WSL2 vhdx) real size, estimated live data, and dead-space ratio read-only at startup; compaction runs only after the user clicks the button (one UAC prompt). A weekly `docker builder prune` plus tmpfs cache mounts keep the disk from growing back, and the sandbox container can be rebuilt from the panel.
- **Global persona editor**: edit and save `SOUL.md` from Settings.
- **Skill install from a local folder path**.
- **Search box** in the plus-panel picker for skills, MCP servers, and graphs.

### Changed

- **Front-end rewritten to minimal UI mode**: the entire original hand-drawn React front-end has been removed. The former UI is published to the official plugin repository as a hand-drawn-style UI plugin, so users who prefer it can install it back. Minimal UI adds a multi-tab panel container with slot/area layout, drag-to-resize width, per-plugin opacity/width, a built-in browser that takes over clicked web links, and panel plugins replicating the former pages (task, memory, market, evolve, sessions).
- **Workflow engine (harness) rewritten**: nodes now exchange self-describing JSON envelopes (`type`/`data`/`mime`/`meta`) with `purrcat://` URIs for file payloads and engine-side type validation; graphs are stored as folders (`graph.json` + `asset/`) with automatic migration on startup. The agent loop node is now driven by the agentloop paradigm plugin and shares the main agent's memory system (memo cache sync). Nodes added: `command`, `file_reader`, `file_writer`, `string`, and a multi-format preview node. Glue nodes removed: `image_generator`, `text_file_reader`, `html_viewer`, `json_builder`, `if_else_router`, `switch_router`, `python_runner`.
- **Evolution factory evaluation overhauled**: sensor protocol self-check (L0/L1), eval assertions and verdict scoring in the MCP factory, refreshed skill/sensor evaluators, and factory reports rendered as self-contained Swiss-style HTML with an iteration archive list.
- **Tool set simplified**: removed the ComputerUse tool and its exclusive dependencies, and removed the install request types from the Request tool.
- **Marketplace**: added the ui-plugin market, agentloop market endpoints and tab, installing skills from a GitHub link, deleting installed plugins, and a reinstall action.
- **Infrastructure**: cross-layer API port coordination between the app layers; host-native settings; per-session token usage (including subagents) persisted and surfaced in the minimal UI ring.
- **AgentLoop message handoff**: injected turns are marked as resume so the loop no longer re-reads upstream input; the graph system prompt is delivered as a trailing user message; check actions warn when `failed_prompt` is missing; an agent loop without input runs with an empty paradigm instead of failing.
- **Graph validation**: every validator check is reported, and branch merges require a summary.
- **Sensor merge**: the protocol check is advisory, and credentials must be filled before merging.
- **Request tool**: test/merge request types removed; KernelUpgrade is split into per-action modules and test results include the sandbox artifact directory.
- **Defaults**: the default model is DeepSeek Flash with vision enabled; the minimal UI chat input grows automatically up to 240px.

### Fixed

- Token ring showing 0 on load — per-session usage is now read from persisted session metadata and restored on init/session switch.
- Config editor failing in minimal mode; sidebar highlight error.
- Subagent branch cancel/delete now match the internal id, wait for teardown, and key active tasks by unique id; `fix the file change accept error when the file is moved`.
- Sensor SRE mismatch caused by a leaked venv environment; MCP subprocess venv env is now stripped before merge.
- Node reset acting on a stale task due to a selection-closure race.
- Background-agent config read error.
- Plugin origin detection on cross-drive roots; stale plugin JS cache and panels overflowing past the viewport.
- Boot-session race, context-ring visibility and link color in minimal UI.
- Stale eval run directory cleaned before copy; bogus token-savings card skipped.
- Skill upgrade target guarded and empty rollback commit tolerated.
- Backend active session not synced when switching or deleting sessions.
- System messages rendered inside the assistant bubble in the task plugin.
- Agent loop re-absorbing upstream input on injection; final memory dumped out of order.
- Built-in browser: bounds not synced per frame, and `target=_blank` links covering the chat instead of opening a new tab.
- Copy of selection and visible text in the built-in browser, with rebuild deferred while selecting.
- `purrcat://` links now resolve through the task artifact endpoint.
- Paradigm switch failures now surface as a toast and restore input focus.
- `on_input_received` firing on non-user input.
- Fetch now returns an explicit refreshing notice; MCP hot-reload failures are reported.
- Session drawer height capped, with session and pending drawers mutually exclusive.
- Bare GitHub repository URLs accepted for skill and graph install.
- Reference panel not closing on outside click.

---

**中文**

### 新增

- **UI 插件体系（`ui-plugin`）**：新增插件类型，开发者可自由定制前端面板的样式与功能。配套热插拔子进程插件运行时、带依赖自动安装的独立插件市场、插件根目录/依赖/来源元数据，以及 `create_ui_plugin` 的 KernelUpgrade 能力与编写指南。
- **极简 UI 与内置插件**：应用现以极简 UI 模式运行，并内置一批必要插件——会话/历史、会话与待审批、任务、记忆图谱、内置浏览器、市场、进化工厂、背景。用户可根据需要搭建专属于自己的沟通信道。
- **开发者文档**：模块化的服务端 API 参考（`docs/api/*`）与插件开发指南（`docs/plugins`：graph / agentloop / sensor / ui-plugin），并加入 CI 校验文档与服务端路由一致。
- **AgentLoop 与 Graph 进化工厂**：在进化面板中创建、编辑并校验 agent loop 与工作流——新增沙盒分类选择、可编辑的图画布、面板内保存与宿主侧校验，不再需要的沙盒可直接删除。工厂同时接入 KernelUpgrade 与 Request 工具。
- **Sensor 运维能力**：展示运行状态并支持停止/重启，新增清除（purge）操作删除已部署脚本，补充 sensor 图标与配置刷新按钮。
- **沙盒磁盘维护**：部署面板在启动时只读展示 Docker 数据盘（WSL2 vhdx）的实际占盘、有效数据估算与空洞占比，超过阈值才提示，用户点击按钮后才执行压缩（一次 UAC 授权）；每周 `docker builder prune` 与 tmpfs 缓存挂载从源头抑制膨胀，并支持一键重建沙盒容器。
- **全局人格编辑器**：在设置中编辑并保存 `SOUL.md`。
- **技能支持从本地文件夹路径安装**。
- **加号面板的选择器新增搜索框**，支持技能、MCP 与图。

### 变更

- **前端改为极简 UI 模式**：删除了全部原有的手绘风格 React 前端。原前端以手绘风格 UI 插件的形式发布到官方插件仓库，偏好原风格的用户可重新安装。极简 UI 新增多标签页面板容器（slot/area 布局、拖拽调宽、每插件透明度/宽度）、接管网页链接的内置浏览器，以及复刻原页面的面板插件（任务、记忆、市场、进化、会话）。
- **工作流引擎（harness）重写**：节点改为交换自描述的 JSON 信封（`type`/`data`/`mime`/`meta`），文件载荷使用 `purrcat://` URI 并在引擎侧做类型校验；图改为文件夹形式存储（`graph.json` + `asset/`），启动时自动迁移。智能体循环节点改由 agentloop 范式插件驱动，并与主 agent 共享记忆系统（memo 缓存同步）。新增节点：`command`、`file_reader`、`file_writer`、`string` 及多格式预览节点。移除胶水节点：`image_generator`、`text_file_reader`、`html_viewer`、`json_builder`、`if_else_router`、`switch_router`、`python_runner`。
- **进化工厂评测体系优化**：新增 sensor 协议自检（L0/L1），MCP 工厂加入评测断言与判定评分，刷新 skill/sensor 评测器，工厂报告改为自包含的瑞士风格 HTML 并带迭代归档列表。
- **工具简化**：删除 ComputerUse 工具及其专属依赖，删除 Request 工具的 install 请求类型。
- **市场**：新增 ui-plugin 市场、agentloop 市场端点与标签页、从 GitHub 链接安装技能、卸载已装插件与"重装"操作。
- **基础设施**：应用各层之间统一 API 端口协调；宿主原生设置；按会话持久化 token 用量（含子代理）并在极简 UI 圆环展示。
- **AgentLoop 消息交接**：注入回合标记为 resume，循环不再重复读取上游输入；图的系统提示改为以末尾用户消息下发；check 动作缺少 `failed_prompt` 时给出告警；无输入的 agent loop 以空范式运行而不再报错。
- **图校验**：上报每一项校验结果，分支合流必须提供摘要。
- **Sensor 合入**：协议自检改为建议性质，合入前必须填写凭据。
- **Request 工具**：移除 test/merge 请求类型；KernelUpgrade 按动作拆分为独立模块，测试结果会带出沙盒产物目录。
- **默认值**：默认模型切换为 DeepSeek Flash 并开启视觉；极简 UI 聊天输入框自动增高至 240px 上限。

### 修复

- 加载时 token 圆环显示为 0——改为从持久化的会话元数据读取按会话用量，并在初始化/切换会话时恢复。
- 极简模式下配置编辑器失效；侧边栏高亮报错。
- 子代理分支取消/删除改为按内部 id 匹配、等待清理完成、按唯一 id 记录活动任务；修复文件移动后接受改动的报错。
- venv 环境泄露导致的 sensor SRE 不匹配；MCP 子进程合并前会剥离泄露的 venv 环境。
- 节点重置因选择闭包竞态而作用于过期任务。
- 后台 agent 配置读取报错。
- 跨盘符根目录下的插件来源识别；插件 JS 缓存过期与面板溢出视口。
- 极简 UI 启动会话竞态、上下文圆环可见性与链接颜色。
- 复制前清理过期的评测运行目录；跳过错误的 token 节省卡片。
- 技能升级目标加保护，并容忍空的回滚提交。
- 切换或删除会话时后端活动会话未同步。
- 任务插件中系统消息被渲染进助手气泡。
- 注入时 agent 循环重复吸收上游输入；最终记忆落盘顺序错乱。
- 内置浏览器边界未逐帧同步，`target=_blank` 链接覆盖聊天区而非新开标签页。
- 内置浏览器选中文本与可见文本的复制，选择期间延后重建。
- `purrcat://` 链接改由任务产物端点解析。
- 范式切换失败现在以 toast 提示并恢复输入焦点。
- `on_input_received` 对非用户输入也会触发。
- Fetch 返回明确的刷新提示；MCP 热重载失败会提示。
- 限制会话抽屉高度，会话与待审批抽屉互斥。
- 技能与图安装接受裸 GitHub 仓库地址。
- 参考面板点击外部不关闭。

## [1.0.0-beta.4]

Distribution model change: the one-line source installer replaces pre-built desktop installers.

**English**

### Added

- One-line installers (Windows / Linux / macOS) — this is now the only install path. The script clones the source, auto-installs missing prerequisites (git / uv / Node.js 18+ / Docker / embedding model) with multi-level fallbacks (winget → official installers → GitHub releases), and registers a global `purrcat` command.
- One-click start and update: `purrcat desktop start` lazily installs dependencies on first launch and boots the desktop app; `purrcat desktop update` pulls the latest source and syncs dependencies.
- Deploy page in Config Center: visual deployment of the embedding model, Docker, and the sandbox image (multi-source pull with automatic fallback: ghcr.io → NJU mirror → Docker Hub), greatly lowering the deployment barrier.
- Agent Loop Editor: edit the execution paradigm (`PARADIGM.yaml`) from the UI, with per-session paradigm selection and hot switching.
- Live streaming of the model's reasoning content into the thinking bubble.
- Vision inline mode.
- Market: batch "install all" button on repo detail pages.

### Changed

- Sensor module refactored onto the ACP protocol: a new ACP server, stdio bridge, and unified message dispatch replace the legacy sensor vocabulary layer; sensors get a dedicated config page with editor relay and stable-path deploy.
- Full UI localization: Chinese/English switching in Config Center, covering chat, market, Agent Loop Editor, sidebar menus and toasts; market plugin details include a zh/en description toggle. Default language is fixed to English instead of following the system language.
- Tool output limits switched from characters to tokens (10,000) with a shared token utility.
- FileSystem list returns single-level `ls`-style output (type/size/mtime); hidden entries are no longer filtered.
- Skill loading returns the full SOP as the tool result.
- Simplified tool result display: the frontend extracts pure content from the JSON wrapper.
- Prompt wording cleanup: replaced "老板" (boss) with "用户" (user) across tool descriptions.

### Fixed

- Data-root migration error on startup.
- Force-interrupt stuck in the "dozing" state; chat action buttons vanishing after interrupt.
- Vision returning empty analysis when thinking models exhausted the max_tokens budget on reasoning.
- Sandboxed Bash: the shared container no longer sleeps on subprocess exit; one automatic retry on EOF.
- Garbled lint-checker output and `biome` not found on Windows.
- Brainstorm sub-agent snapshots missing sibling tool results in the same batch; sub-agent final reply is now appended to the branch finish notification.
- Browser webview covering the chat area after closing the panel, and stale pages after closing a tab.
- Terminal view error, file-url parse error, and chat draft restore broken by React StrictMode double-run.
- Embedding model no longer auto-downloads at startup (the Deploy page is the single writer); onnx/openvino exports skipped with a corrected size hint.
- Installer hardening: BOM stripped from `install.ps1` for `irm | iex` compatibility, `npm.cmd` used to bypass execution-policy blocking, and Node/uv/git fallbacks improved.

---

**中文**

### 新增

- 一键安装指令（Windows / Linux / macOS），并成为唯一的安装方式：脚本自动克隆源码、补齐缺失的前置依赖（git / uv / Node.js 18+ / Docker / 向量模型，内置多级回退：winget → 官方安装器 → GitHub Releases），并注册全局 `purrcat` 命令。不再提供打包好的安装包。
- 一键启动与一键更新：`purrcat desktop start` 首次启动自动安装依赖并拉起桌面端；`purrcat desktop update` 拉取最新源码并同步依赖。
- 配置中心新增部署页面：向量模型、Docker、沙箱镜像全部可视化部署（镜像多源拉取自动回退：ghcr.io → 南大镜像站 → Docker Hub），进一步降低部署难度。
- 主循环编辑器：在界面中直接编辑执行范式（`PARADIGM.yaml`），支持按会话选择范式并热切换。
- 模型思考内容实时流式展示到思考气泡。
- 视觉内联模式。
- 市场：仓库详情页新增"全部安装"批量按钮。

### 变更

- Sensor 模块基于 ACP 协议重构：新增 ACP 服务端、stdio 桥接与统一消息分发，移除旧版 sensor 词汇层；Sensor 提供独立配置页，支持编辑器中继与稳定路径部署。
- 界面完整本地化：配置中心支持中英文切换，覆盖聊天、市场、主循环编辑器、侧边栏菜单与提示语；市场插件详情支持中英文描述切换。默认语言固定为英文，不再跟随系统语言。
- 工具输出上限从字符数改为 token 数（10000），使用统一的 token 计算工具。
- 文件列表改为单层 `ls` 风格输出（类型/大小/修改时间），不再过滤隐藏条目。
- 技能加载返回完整 SOP 作为工具结果。
- 简化工具结果展示：前端从 JSON 包装中提取纯内容。
- 提示词措辞清理：工具描述中的"老板"统一改为"用户"。

### 修复

- 启动时数据根目录迁移报错。
- 强制中断卡在"打盹"状态；中断后聊天操作按钮消失。
- 思考模型把 max_tokens 预算耗尽在推理上导致视觉分析返回空内容。
- 沙箱 Bash：子进程退出不再休眠共享容器；EOF 时自动重试一次。
- Windows 下检查器输出乱码、找不到 `biome`。
- BrainStorm 子代理快照丢失同批次兄弟工具结果；子代理最终回复现在会追加到分支完成通知中。
- 关闭面板后浏览器 webview 遮挡聊天区域、关闭标签页后显示旧页面。
- 终端视图报错、文件 URL 解析错误、React StrictMode 双执行导致草稿恢复失败。
- 向量模型不再在启动时自动下载（部署页面为唯一入口）；跳过 onnx/openvino 导出并修正体积提示。
- 安装脚本加固：`install.ps1` 去除 BOM 以兼容 `irm | iex`、改用 `npm.cmd` 绕过执行策略限制、完善 Node/uv/git 回退逻辑。

## [1.0.0-beta.3]

Bug-fix and stability release.

### Fixed

- Electron process lifecycle hardening: single-instance lock (second launch focuses the existing window), auxiliary windows destroyed on close, and a quit watchdog to prevent orphaned backend processes.
- Browser panel: tab close now activates the correct neighbor tab, and view focus handling fixed.
- Harness DAG engine: reload error fixed.
- Long-term memory stayed empty in fresh installs: the memory worker now defers (instead of dropping) pending experiences while the embedding model is unavailable.
- Terminal failed to spawn when the agent_vm working directory was missing.
- Bash tool: default timeout reduced to 30s; timeout errors now report the actual limit and include partial output captured so far.
- Skill trigger test scoring miscalculation fixed.

### Changed

- Config center: model form drafts survive tab switches and collapse; default vision template updated to `openai:deepseek-v4-flash-vision-exp`.
- Subprocess PATH is enriched from the Windows registry, so dependencies installed after the backend starts are found without a reboot.
- UI lint cleanup across ChatPage, ConfigModal, AgentBrowserPanel and IDEPanel.

## [1.0.0-beta.2]

Bug-fix and stability release.

### Fixed

- MCP sessions are no longer recycled mid-task: `callmcp` now runs in-process instead of a subprocess, so long-lived MCP servers (e.g. Chrome via chrome-devtools) stay alive across tool calls. Anti-hang protection via a configurable timeout on tool calls.
- Terminal failed to connect in some scenarios.
- Opening a page in the external browser misbehaved.
- MCP config template produced invalid `env` entries.
- UI refresh error after merging MCP market installs.

### Changed

- The agent now has full access to files inside the sandbox.

### Docs

- Requirements slimmed down (Docker core-only), GOAL.md mechanism and PARADIGM added to the architecture overview.

## [1.0.0-beta.1]

First public beta release.

### Added

**Hybrid Memory and Knowledge Graph**

- Three-tier memory architecture: short-term working memory (`memo`), core general memory (`MEMORY.md`), and long-term structured memory (PurrMemo).
- Episodic memory engine (SQLite + FTS5) and semantic memory engine (ChromaDB + NetworkX).
- RRF hybrid retrieval fusing BM25 keyword matching and vector search, executed concurrently.
- Background daemon for asynchronous memory digestion, with a decay mechanism that cleans up long-unused memories.
- Knowledge graph with dynamic relation strengthening/weakening and HTML visualization export.
- Memory page in the UI: events, experiences, graph view, and a MEMORY.md editor.

**Harness DAG Workflow Engine**

- Multi-agent concurrent execution under a single persona, avoiding inter-agent natural-language chatter.
- 20 built-in node types, including conditional routing (if/else, switch), LLM-vision image generation, human intervention, and template rendering.
- Safe rollback: inject commands at any node; downstream states are cleared for breakpoint recovery.
- Workflows load from a single JSON file and hot-update at runtime.

**Secure Toolchain**

- Sandboxed Bash: commands run in isolated Docker containers, with optional directory mounts.
- FileSystem suite (read / edit / write / search / glob) with PDF/DOCX/XLSX converted to Markdown via MarkItDown.
- Physical black/white lists for cross-boundary file operations; exports trigger automatic Git snapshots.
- Native tools: CallMCP, hybrid Search, Fetch, Memo, Task, BrainStorm, KernelUpgrade. External MCP servers supported.

**Agent Core**

- Git-style session branching: new, branch, and switch sessions.
- Automatic repair: malformed tool calls are intercepted and rolled back to a safe state.
- Context truncation: older history is replaced by memo summaries at safe cut points when token limits are exceeded.
- Persona system: `SOUL.md` defines values; a heartbeat-driven mechanism (Heartbeat + GOAL.md) patrols and reports during idle time.
- Dedicated vision consultant isolates image processing from the main session.
- Customizable agent loop: the execution paradigm (triggers, lifecycle hooks, periodic injections, tool-use checks, loop exit conditions) is defined declaratively in `PARADIGM.yaml` using near-natural-language rules — rewrite the loop's behavior without touching core code.

**Self-Evolution**

- Skill factory: the agent authors and upgrades its own skills in an isolated evolution sandbox, complete with generated scaffolding, guides, and eval cases; skills that pass evaluation are promoted into the live retrieval tree.
- MCP factory: same mechanism for MCP servers — scaffold, build, and evaluate new MCP servers autonomously, then register them into the tool tree.

**Proactive Perception**

- Sensor framework: independent subprocesses with PEP 723 inline dependencies (managed by uv), communicating over Stdio JSON-RPC.
- Built-in sensors: System (heartbeat/polling), Feishu (WebSocket), RSS, and Audio (Whisper + pyttsx3).

**Model Gateway**

- API key load balancing with idle-first key allocation.
- Semaphore queuing and jittered exponential backoff (up to 8 retries).
- Strong key-to-session binding for stable KV cache hit rates across session switches.

**Desktop Client and Distribution**

- Electron desktop client with built-in browser tabs and terminal.
- Web UI mode for lightweight deployment (`python main.py --api --headless`).
- Cross-platform builds: Windows (NSIS), macOS (arm64 dmg), Linux (AppImage).
- In-app auto-update on Windows and Linux via GitHub Releases, with differential downloads.
- Release automation: one-command tagging, changelog extraction, and asset upload via GitHub Actions.

**CLI**

- `purrcat setup`: one-step environment initialization (uv, Docker, embedding model, Playwright).
- `purrcat install`: install extensions (skill, node, graph, mcp).

This list highlights the major capabilities; more features are documented at [purrpod.github.io](https://purrpod.github.io/).

### Known Issues

- The application is unsigned. Windows SmartScreen may warn on first launch (choose "Run anyway"); on macOS, right-click the app and choose Open to bypass Gatekeeper.
- macOS builds do not support silent auto-update (requires an Apple Developer certificate); download the new dmg manually.
- Sandboxed Bash requires Docker; the tool is unavailable without it.
- Local file access, terminal, and related features depend on the Electron runtime and may misbehave in a plain browser.
