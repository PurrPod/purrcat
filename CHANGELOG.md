# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.3.0]

**English**

### Added

- **Embedding source probing**: when no source is configured explicitly, the download probes `hf-mirror.com` and `huggingface.co` first and tries the faster one first; unreachable sources stay at the end instead of being dropped.
- **Sandbox image source probing**: the sandbox pull now reads each registry's manifest and downloads the first bytes of a layer before ranking `ghcr.io` and Docker Hub, so a source that serves manifests but stalls on blobs is treated as unavailable; the NJU GHCR mirror was dropped after it kept serving manifests while timing out on layer blobs; a custom registry from Settings > Deploy stays first without probing.
- **Image reads**: `FileSystem(read)` now routes png/jpg/jpeg/gif/webp through the vision path — inline injection when the active model supports vision (copies kept under the session `attachment/` directory) and vision-advisor analysis otherwise; pass `content` on the `read` action to give the advisor a custom prompt; chat history keeps the clickable file-name step for image reads.
- **Streaming file reads**: plain-text reads stream only the requested line window instead of loading the whole file; files above 10 MB skip the total-line count and report `has_more`; binary/rich-text files are sniffed from an 8 KB header and capped at 50 MB before MarkItDown conversion.
- **Path-filtered search**: `FileSystem(search)` accepts a `glob` filter such as `**/*.py`; traversal now prunes only known build/cache directories instead of every dot-directory, so `.github/` and `.gitignore` are searchable; the 50-hit truncation notice now reports truncation without inflating the match count; long matched lines are clipped around the hit, files fall back from UTF-8 to GB18030, skipped binary files and symlink directories are reported by count, and each regex call has a timeout to stop catastrophic backtracking.
- **Glob traversal**: `action=glob` prunes the same ignored directories (including `.next`, `coverage`, `out`, `bin`, `obj`), reports when the 100-file result is truncated, normalizes a leading `./`, and shares the `**` matching semantics with search (`*` alone matches the file name at any depth); supports `{a,b}` brace expansion, literal `[` via `[[]`, rejects directory-style trailing slashes with a `list` hint, and reports skipped symlink directories by count.
- **Skill CLI tools**: skills may declare an optional `scripts/tools.json`; a new l2 stage runs each registered script's dependency-free `--help` to check usage and parameters, the l3 content reviewer checks `--help` usability and description consistency, the l3 QA judge checks whether the tools were actually used and worked, and the UI renders the l2 help matrix plus l3 script/usability results.
- **Preview folder action**: `preview.openFolder` is now accepted as a `callAction` id alongside `preview.openFile`, so plugins can open directories without guessing the event-only name.
- **l3 merge guidance**: the l3 completion notice now includes review score, QA verdict and top issues, and tells the agent to read the report suggestions before merging.
- **UI plugin guide**: the default minimalist tokens are mandatory unless the user asks for a style; task lifecycle guidance now requires persisting `task_id`, polling `/api/tasks/{id}/state`, refreshing history, and treating `result.json` as an artifact rather than the status source.
- **Sub-agent branch metrics**: each sub-agent branch now persists `window_token` and `consumed_tokens` in `meta.json`; the branch menu shows cumulative token usage and current context usage (percent of the model limit) per branch, and the `/api/sessions/{session_id}/branches` response documents both fields.

### Changed

- **Flat model config**: `model.json` now uses a single `models` list keyed by `id` instead of the `main` / `task` / `vision` sections. Top-level `main` and `vision` fields lock the default model and vision-advisor ids; if either id is missing or stale, `main` falls back to the first entry and `vision` to the first usable `vision=true` entry, with a warning. List order is display-only. Duplicate model names are allowed because `id` is the identity; `model` is the raw API model name. No migration is provided for the old structure.
- **Graph/agentloop merges**: `KernelUpgrade(action="merge")` now writes graph and agentloop changes directly without a Yes/No request; skill and sensor merges still require approval. After any successful merge the sandbox workplace directory is removed so the evolution factory no longer lists merged objects.
- **Skill eval tool usage**: the QA judge prompt now specifies each tool's `name` / `used` / `worked` / `issues` / `evidence`; the l3 UI and completion notice read that schema strictly instead of guessing legacy field names, so script usage is no longer rendered as unused or broken.
- **Skill merge guard**: merging a skill now fails immediately while its l0/l1/l2 precheck or l3 skill-eval is still running, before any approval request is created; the API returns 409 for the same case.
- **Concurrency default**: model concurrency now falls back to `3` when `concurrency` is missing, non-numeric, or non-positive; the same default applies to the per-API-key semaphore.

### Fixed

- **Legacy task cores**: resuming a task whose saved `core` predates the flat model config (for example `openai:deepseek-v4-flash`) now falls back to the configured `main` model and logs a warning instead of crashing while constructing the task model.
- **Partial task instances**: a task is now registered in the in-memory registry only after graph loading, model creation, and checkpoint restore all succeed. A failed constructor no longer leaves an all-`ready` instance that would rerun already completed nodes on the next instruction injection.
- **Markdown inline images**: the file-manager Markdown preview now resolves relative, root-relative and `file://` image paths against the opened file's directory and serves them through `/api/filesystem/preview`, so embedded images render instead of showing broken icons.
- **Native browser vs pinned session**: in tile mode with the session pinned left or right, the built-in browser's native view is now clipped to the strip's visible area (the intersection with its scrolling ancestors), so scrolling a browser tile under the pinned session no longer lets the native view cover it.
- **Chat image layout**: consecutive local images in chat markdown are grouped into a responsive gallery (thumbnails 140–200px, several per row), and a standalone image is capped at 280px instead of filling the bubble.

### Removed

- **MCP evolution factory**: `KernelUpgrade` no longer supports `type="mcp"`; the MCP factory, test pipeline, `mcp_merge` request type, evolution-factory UI tab, docs and specs are removed. MCP runtime (`CallMCP`, `Fetch(source="mcp")`, `mcp_config.json`, hot reload) and existing MCP artifacts are unchanged; local deterministic tools now live in skill `scripts/` CLI tools.
- **Task vision action**: the `Task` tool no longer exposes `action="vision"` or the `attachment_paths` / `prompt` parameters; image reading and advisor prompts now go through `FileSystem(action="read")`.

**中文**

### 新增

- **嵌入下载源探测**：未显式配置下载源时，先探测 `hf-mirror.com` 与 `huggingface.co` 并优先使用延迟更低的源；探测失败的源排在末尾继续尝试，而不是直接丢弃。
- **沙盒镜像源探测**：拉取沙盒镜像前先读取各 registry 的镜像清单并下载一小段 layer，确认清单与层数据都可取后再按延迟排序，只返回清单但层数据超时的源视为不可用；南大 GHCR 镜像因清单正常但层数据持续超时已移除；探测失败的源排在末尾兜底。设置页配置的自定义镜像源保持第一且不探测。
- **read 图片**：`FileSystem(read)` 支持 png/jpg/jpeg/gif/webp；当前模型支持视觉时直接注入对话（图片副本存入会话 `attachment/`），否则交给视觉顾问分析；`read` 可用 `content` 传入顾问提示词。聊天历史仍显示可点击的文件名步骤。
- **read 流式读取**：纯文本只流式读取请求的行窗口，不再整文件载入内存；超过 10MB 的文件不统计总行数，改为返回 `has_more`；二进制/富文本先嗅探 8KB 文件头，超过 50MB 时不再尝试 MarkItDown 转换。
- **search 路径过滤**：`FileSystem(search)` 新增 `glob` 参数（如 `**/*.py`）；遍历只跳过已知构建/缓存目录，不再一刀切跳过所有点目录，`.github/`、`.gitignore` 可被搜索；50 条截断提示不再计入匹配数；超长命中行只返回命中位置附近的片段；文件读取从 UTF-8 回退到 GB18030；跳过的二进制文件与符号链接目录会按数量提示；单次正则匹配带超时，避免灾难性回溯卡死。
- **glob 遍历**：`action="glob"` 使用相同的目录剪枝（新增 `.next`、`coverage`、`out`、`bin`、`obj`），超过 100 条时明确提示截断，支持开头的 `./` 归一化，并与 search 共用 `**` 语义（不含 `/` 时按任意层级的文件名匹配）；支持 `{a,b}` 展开，字面 `[` 用 `[[]`；目录式尾斜杠会提示改用 list，跳过的符号链接目录会按数量提示。
- **技能 CLI 工具**：技能可选提供 `scripts/tools.json` 注册表；新增 l2 阶段运行注册脚本的无依赖 `--help`，检查 usage 和参数说明；l3 内容审查员检查 `--help` 可用性与描述一致性，l3 QA 裁判检查工具在实际任务中是否被正确使用、是否可用，UI 分别渲染 l2 帮助矩阵与 l3 脚本/使用情况。
- **目录打开动作**：`preview.openFolder` 现在也可作为 `callAction` 的 actionId 使用（与 `preview.openFile` 等价），插件可以直接打开目录，不必再猜它只是事件名。
- **l3 合并提示**：l3 完成通知新增内容审查得分、QA 结论与主要问题，并明确提醒 Agent 合并前先读报告建议。
- **UI 插件指南**：默认 minimalist 语义 token 改为强制要求（除非用户明确指定风格）；任务生命周期新增 `task_id` 持久化、`/api/tasks/{id}/state` 轮询、历史页刷新，以及“`result.json` 只是产物、不是状态源”的约定。
- **子代理分支指标**：每个子代理分支在 `meta.json` 中记录 `window_token` 与 `consumed_tokens`；分支菜单按分支展示累计 token 消耗与当前上下文占用率（占模型上限的百分比），`/api/sessions/{session_id}/branches` 的响应字段同步补充。

### 变更

- **模型配置平铺化**：`model.json` 从 `main` / `task` / `vision` 三段改为单一 `models` 列表，以 `id` 作为唯一身份。顶层 `main` / `vision` 锁定主模型与视觉顾问的 id；指向失效时 `main` 回退第一项、`vision` 回退第一个可用的 `vision=true` 模型，并输出告警。列表顺序仅用于展示。允许不同 `id` 使用同名 `model`；`model` 是实际发给 API 的模型名。旧结构不做迁移。
- **Graph/AgentLoop 合并**：`KernelUpgrade(action="merge")` 对 graph 和 agentloop 校验通过后直接写入正式目录，不再发起 Yes/No 审批；skill 与 sensor 仍保留审批。所有类型合并成功后都会删除对应的沙盒工作区，进化工厂不再保留已合并对象。
- **技能评测工具使用**：QA 裁判提示词现在明确每个工具的 `name` / `used` / `worked` / `issues` / `evidence`；l3 界面和完成通知严格按该 schema 读取，不再猜测旧的字段名，脚本使用情况不会再被误显示为未使用或异常。
- **技能合并保护**：技能在 l0/l1/l2 预检或 l3 skill-eval 运行期间发起合并会直接失败，不再创建审批请求；同场景下 API 返回 409。
- **并发默认值**：`concurrency` 缺失、非数字或非正数时默认按 `3` 处理；按 API Key 创建的信号量也使用同一默认值。

### 修复

- **旧任务模型回退**：恢复 `core` 仍是旧格式（如 `openai:deepseek-v4-flash`）的后台任务时，自动回退到配置的 `main` 模型并输出告警，不再在构造模型时直接崩溃。
- **半成品任务实例**：任务只有在图加载、模型创建与检查点恢复全部成功后才注册进内存注册表；构造函数失败不会再留下全 `ready` 的实例，避免下一次注入把已完成的节点重新跑一遍。
- **Markdown 内联图片**：文件管理器的 Markdown 预览会把相对路径、盘根路径与 `file://` 图片按当前文件所在目录解析，并通过 `/api/filesystem/preview` 加载，内嵌图片不再显示为裂图。
- **固定会话与内置浏览器**：平铺模式下会话固定到左侧或右侧时，内置浏览器的原生视图会裁剪到窗口条可见区域（与滚动祖先取交集），浏览器窗口滚到固定会话下方时不再盖住会话面板。
- **聊天图片排版**：聊天 Markdown 中连续的多张本地图片会收进响应式画廊（缩略图 140–200px，一行多张），单张图片最大 280px，不再铺满气泡。

### 移除

- **MCP 进化工厂**：`KernelUpgrade` 不再支持 `type="mcp"`；MCP 工厂、测试流水线、`mcp_merge` 请求、进化工厂 UI 标签、文档与 spec 一并移除。MCP 运行时（`CallMCP`、`Fetch(source="mcp")`、`mcp_config.json`、热加载）与存量 MCP 工件保持不变；本地确定性工具改由 skill `scripts/` CLI 工具承载。
- **Task 视觉动作**：`Task` 工具不再提供 `action="vision"` 及 `attachment_paths` / `prompt` 参数；读取图片与顾问提示词统一走 `FileSystem(action="read")`。

## [1.2.0]

A release centered on GenUI and the agent runtime: interactive charts with hover tooltips and wheel zoom, inline widgets, a reorganized skill manual, plus unified worker dispatch, skill/MCP injection modes, compaction archives and documented API fields.

**English**

### Added

- **API field semantics**: every request-body field in `src/server/api` now carries `Field(description=...)`, so `GET /openapi.json` and the generated docs explain each parameter; a new L3 contract test fails when a request field lacks a description.
- **Unified executor dispatch**: `Task` dispatches by `executor` + `worker_kind` — a graph (`worker-team`, multi-agent) or an `enable: worker` agentloop (`worker`, single agent); agentloops are synthesized into a fixed single-node graph in memory (never written to `GRAPHS_DIR`) and listed together with graphs via `Task(action="list_workers")` and `GET /api/workers`.
- **Worker agentloops**: AgentLoop YAML accepts `enable` (`main` / `worker`, single or list; default `main`) and `model`; only `main` loops appear in the chat paradigm list, and worker loops can be resumed from the `meta.json` graph snapshot without depending on graph files.
- **`default_worker` agentloop**: the built-in `default_worker` (`enable: worker`) mirrors the `default` hook set minus `@SOUL` and the `purrcat-genui` skill, so background tasks follow the same loop; omitting `executor` dispatches to it.
- **Worker management**: `GET /api/paradigms?include_workers=true` exposes worker-only loops to the plugin manager while the chat paradigm selector keeps filtering them; built-in `default_worker` / `visual_worker` are synced from their bundled templates on startup instead of only being seeded when missing.
- **Visual acceptance worker**: built-in `visual_worker` (seeded into `~/.purrcat/paradigms/`) uses the `mcp_info` hook to load chrome-devtools tool names, then inspects real pages at desktop / 600px / 375px widths and reports layout, overflow, console and interaction issues.
- **Hook skill/MCP injection modes**: `skill_info` and the new `mcp_info` accept `type: info` (skill descriptions / MCP tool names) or `type: full` (whole `SKILL.md` / tool descriptions plus parameter schemas); omitted `type` keeps the old description-only behavior.
- **Compaction history archive**: every memory compaction moves the full window into `<session>/archives/`, and the history API concatenates archives, a `context.compacted` marker and the current window so the chat keeps showing pre-compaction messages while the model only sees the compacted window.
- **Context budget alias**: `@BUDGET` expands to `当前上下文占用率：38%` and appends a wrap-up/`compact` warning at ≥70%; the default paradigm injects it every 10 loop rounds.
- **Hard context compaction**: main, subagent and background harness loops share the same 90% check, handoff prompt and system+summary rebuild; raw history is archived before every compaction, and `Memo(compact)` works in background tasks too.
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
- **Update check**: Settings now opens on a new Home tab showing the running version and checking GitHub Releases (10-minute cache); `GET /api/config/update` returns the latest tag, release notes, publish time and release URL, and accepts `PURRCAT_GITHUB_TOKEN` for private repositories or API rate limits.
- **Installer navigation**: every setup step gains a Back button, and the step indicator now shows numbered circles, check marks and connecting lines.
- **Portable installer**: the setup app now installs the prebuilt desktop build from a bundled `payload.7z`, registers the `purrcat` command, shortcuts and an Apps & features entry, then guides through embedding-model download, LLM configuration and runtime dependency checks.
- **Deploy CLI**: `main.py --check-deps` / `--deploy <item>` reuse the deploy probe and installers for the installer, emitting a line-based `@@{json}` protocol with streamed logs.
- **Uninstaller**: `PurrCat.exe --uninstall` removes shortcuts, the `purrcat` command, the registry entry and the install folder, with optional deletion of the embedding model and `~/.purrcat`.
- **Installer build pipeline**: `npm run dist:installer` rebuilds the backend, desktop build, payload archive and portable setup exe, asserting that `ui/web-minimal` and the nine builtin plugins are present.
- **File manager panel**: a builtin file panel with a VS Code-style activity bar switching between a colorful grid "file manager" and a collapsible explorer tree, lazy-loading with chunked rendering, tabbed independent preview/editing (text, code, Markdown and HTML can be saved), and drag-to-chat file references; the explorer starts empty with an "open folder" action, and local file links from chat only open the preview without touching the tree.
- **Office preview**: `GET /api/filesystem/office-pdf` converts `doc/docx/xls/xlsx/ppt/pptx` with a locally installed LibreOffice or, on Windows, the installed Word/Excel/PowerPoint via COM (never bundled) and serves the PDF to Chromium's viewer; when no engine is found the panel falls back to MarkItDown Markdown.
- **Composer draft**: the chat input mirrors its unsent text into `localStorage`, so refreshing the page or switching between sessions keeps the draft; it is cleared only after a successful send.

### Changed

- **Web search provider**: `Search(route="web")` now queries the free Exa MCP endpoint (`mcp.exa.ai/mcp`, `web_search_exa`) first and falls back to the Bing scraper only when Exa is rate-limited, unreachable or returns no valid result; results keep the `title` / `url` / `snippet` contract, with Exa highlights used as snippets. Both paths try a direct connection first, then the detected local proxy.
- **Console logs**: backend `print` output is now concise English with `[Info]` / `[Debug]` / `[Warn]` / `[Error]` tags, with no emoji or Chinese characters; verbose internal traces are marked `[Debug]`.
- **Release automation**: publishing a GitHub Release or running the `PurrCat Release` workflow now builds the Windows portable installer on `windows-latest` with `npm run dist:installer` and uploads `PurrCat-Setup-<version>.exe` to the release; package versions are synced from the tag automatically.
- **Installer UX**: setup is now a single centered column with actions grouped in the footer; picking an install folder appends `PurrCat`; the model step takes model name (`deepseek-flash`), API key and base URL (`https://api.deepseek.com`) with a "configure later" path; dependency checks add Git with one-click install; the window shows version 1.2.0.
- **Local API binding**: the backend listens on `127.0.0.1` by default (set `PURRCAT_API_HOST=0.0.0.0` to let the Docker sandbox reach it), so first launch triggers at most one Windows firewall prompt.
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

- **Edit diagnostics**: a missing `old_string` no longer claims another agent changed the file; ambiguous matches now report the matching line numbers.
- **Chat links**: link clicks in messages (including GenUI Markdown) are now handled by the host instead of navigating the chat iframe; external URLs and `/api/*` previews open in the built-in browser, `/agent_vm/*` files open in the file preview panel, and `javascript:` / `data:` anchors are blocked.
- **API port**: the desktop backend now starts scanning at `27182` (falling back to `27183`, `27184`, …) instead of `8000`, avoiding collisions with common local services.
- **Installed size display**: the uninstall registry entry now reports the real install-folder size instead of a hardcoded 1,500,000 KB, so Windows Settings no longer shows ~1.49 GB for a ~590 MB install.
- **Uninstaller discoverability**: the installer now always writes `卸载 PurrCat.lnk` next to `PurrCat.exe`, so the uninstaller is visible in the install folder even when the Start menu shortcut is disabled.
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

---

**中文**

本次版本聚焦 GenUI 与 Agent 运行时：交互式图表（悬浮提示、滚轮缩放）、内联小组件、重新组织的技能手册，以及统一 worker 调度、Skill/MCP 注入模式、压缩归档与 API 字段文档。

### 新增

- **API 字段语义**：`src/server/api` 中每个请求体字段都带上 `Field(description=...)`，`GET /openapi.json` 与生成文档会解释每个参数；新增 L3 契约测试，请求字段缺少描述时直接失败。
- **统一执行器调度**：`Task` 按 `executor` + `worker_kind` 分发——graph（`worker-team`，多 Agent）或 `enable: worker` 的 agentloop（`worker`，单 Agent）；agentloop 在内存中合成为固定的单节点 graph（不写入 `GRAPHS_DIR`），并通过 `Task(action="list_workers")` 与 `GET /api/workers` 和 graph 一起列出。
- **Worker agentloop**：AgentLoop YAML 支持 `enable`（`main` / `worker`，单个或列表，默认 `main`）与 `model`；只有 `main` 循环出现在聊天范式列表，worker 循环可从 `meta.json` 的 graph 快照恢复，不依赖 graph 文件。
- **`default_worker` agentloop**：内置 `default_worker`（`enable: worker`）复用 `default` 的 hook 结构，只去掉后台用不了的 `@SOUL` 与 `purrcat-genui` 技能；省略 `executor` 时分发到它。
- **Worker 管理**：`GET /api/paradigms?include_workers=true` 为插件管理返回仅 worker 的 AgentLoop，聊天范式选择仍保持过滤；内置 `default_worker` / `visual_worker` 启动时与随包模板同步覆盖，不再只在缺失时播种。
- **视觉验收 worker**：内置 `visual_worker`（启动时写入 `~/.purrcat/paradigms/`）通过 `mcp_info` hook 加载 chrome-devtools 工具名，然后在桌面 / 600px / 375px 宽度下检查真实页面，报告布局、溢出、控制台与交互问题。
- **Hook skill/MCP 注入模式**：`skill_info` 与新增的 `mcp_info` 支持 `type: info`（技能描述 / MCP 工具名）或 `type: full`（完整 `SKILL.md` / 工具描述与参数 schema）；省略 `type` 时保持原有的仅描述行为。
- **压缩历史归档**：每次记忆压缩都会把完整窗口移入 `<session>/archives/`，历史 API 会拼接归档、`context.compacted` 标记与当前窗口，使聊天仍显示压缩前的消息，而模型只看到压缩后的窗口。
- **上下文预算别名**：`@BUDGET` 展开为 `当前上下文占用率：38%`，达到 70% 时追加收尾与 `compact` 警告；默认范式每 10 轮注入一次。
- **硬性上下文压缩**：main、subagent 与后台 harness 任务共用 90% 阈值、交接提示词与「系统提示 + 摘要」重建逻辑；每次压缩前都会原样归档完整历史，后台任务也支持 `Memo(compact)`。
- **Memo 上下文动作**：`Memo(action="compact")` 进入现有摘要循环，重建系统提示并只保留交接摘要；`Memo(action="get_budget")` 返回 `@BUDGET` 文本。
- **项目文档仓库**：创建项目时会初始化 `agent_vm/project_memory/<id>/`，包含 `README.md`、`docs/` 与 `notes/`，并作为 git 仓库完成首次提交；该项目中的新会话会收到仓库路径以及 `git log` / `git diff` 交接指引。
- **任务耗时 API**：`GET /api/tasks/{id}/elapsed` 返回任务墙钟时间（运行中实时，结束后累计），检查点目录名会清理 Windows 保留字符。
- **任务分发来源**：每个后台任务在 `meta.json` 记录分发者（`user` / `ui:<plugin_id>` / `agent` / `sensor` / `evolve` / `system`），`GET /api/tasks` 以 `source` 返回；UI 插件向 `POST /api/tasks/run` 传 `plugin_id`。
- **内置技能**：`purrcat-genui` 位于 `src/utils/builtin_skills/`，启动时若 `~/.purrcat/skills/` 缺失则复制过去，已有用户副本不受影响。
- **GenUI 图表与视图升级**：`Chart` 柱体在数据帧之间弹簧过渡，折线/面积图随 `RangeSlider` 选区缩放；新增 `ComboChart`（双轴柱状 + 折线）与 `CandleChart`（OHLC 蜡烛 + 均线）；新增 `RangeSlider`（双手柄刷选、实时写回状态）、`Tabs` 与 `Stat`；`SegmentedControl` 支持滑动胶囊与 `plain` 变体。
- **`StatCard` 指标卡**：新 GenUI 组件把单个 `Stat` 包进固定 `md` 字号的描边卡片，让一排 KPI 有可见卡片面且字号统一；技能推荐独立指标使用 `Grid([StatCard(...)], n)`。
- **内联 GenUI 小组件**：助手消息支持 `genui-inline` / `openui-inline` 围栏块，并就地挂载到正文流中，小组件可以零散分布在回复里，无需 `.genui` 文件或独立卡片；`Carousel` 子项宽度支持 CSS 长度并按容器夹紧。
- **GenUI 生成指引**：内置技能要求 Agent 直接发送 DSL，不做浏览器/预览验证；大视图优先 `.genui` 文件，`genui-inline` 只用于小流内小组件；2–4 个 `Stat` 用柔和 `Card` 包裹；对 Agent 隐藏 Markdown 等价组件（`Title`/`Text`/`Table`/`List`/…）文档，让 GenUI 只用于图表、指标、输入、地图与交互。这些组件的渲染能力保留，以兼容外部 OpenUI。
- **GenUI 水平排版指引**：技能文档把 `Grid` 作为 2–4 个等宽项目/卡片的默认选择（`minWidth` 自动折行），说明 `Row`/`Col` 的第二个参数是间距而非列数，并补充并排卡片示例。
- **UI 插件指南**：`KernelUpgrade` 在 `create` / `upgrade` 时把编写指南复制到生成插件的 `guide/`；`SKILL.md` 按模块索引参考（会话 / 配置 / 文件 / 容器 / 插件 / 浏览器 / 事件），Agent 只读所需部分，旧的内联指南生成器已移除。
- **Sensor / MCP 编写指南**：`KernelUpgrade` 为 `sensor` 与 `mcp` 的 create/upgrade 提供渐进披露技能到沙盒 `guide/`（`SKILL.md` + 分主题 `references/`，MCP 另有 `templates/`）；内联 `GUIDE.md` 生成器移除，MCP `evaluation.py` / `evals.json` 从模板读取。
- **AgentLoop / Graph 编写指南**：`KernelUpgrade` 为 `agentloop` 与 `graph` 的 create/upgrade 提供同样的渐进披露技能到沙盒 `guide/`；内联 `GUIDE.md` 生成器移除，校验器仍以 `evals/validate.py` 复制。
- **聊天来源**：`chat.send` / `chat.sendBatch` 现在带上宿主派生的 `source: "ui:<plugin_id>"`；事件仍保持 `type: "user"`，输入 hook 照常执行；历史视图显示 `ui:<plugin_id>` 标签（任务分发已使用相同前缀）。Sensor 提示现在携带 `source: "sensor:<name>"`，同时保留给 Agent 的 `[name]` 文本前缀。
- **应用通知对话框**：任意 UI 插件可通过 `dialog.message`（`title` / `description` / `options`）弹出宿主级模态框，返回所选选项 id，并在打开期间广播 `host.nativeCover`。
- **默认范式重置**：`POST /api/paradigms/reset` 恢复随包默认的 `default.yaml`；Agent Loop 页面只在默认文件上显示“恢复默认”按钮。
- **Hook 搜索路由**：`search` 动作支持 `limit`（每条路由 1–15）、`min_score`（置信度阈值，默认 0.30）与 `route: all`，并行搜索 `local` 与 `memory` 并注入合并结果。
- **搜索置信度过滤**：`skill` / `mcp` / `local` 结果低于 `min_score`（默认 0.30）会被 `Search` 工具与 hook 丢弃；`memory` 路由用同一阈值过滤事件融合分、经验相似度与 graph 置信度；`web` 结果没有相似度分数，保持原样。
- **记忆分数显示**：融合事件命中现在在时间戳旁显示归一化相关度（`[0.98] …`），与经验区一致。
- **内置 skill_eval graph**：`skill_eval` 现在随 `default` 一起放在 `src/harness/graph_templates/`，启动时逐字节同步；两个内置 graph 均被工厂、画布保存与市场卸载拒绝，画布标记为只读。其 worker/judge persona 现在走 `on_build_system_prompt`，废弃的 `role` 卡片接线已移除。
- **向量索引重建**：集合会记录 `embedding_model`；`scripts/reindex_memory.py`、`POST /api/config/memory/reindex` 与记忆设置按钮会重建全部向量，11.18 时期的过期向量会在健康检查中标记，直到重建完成。
- **启动嵌入检查**：后端仅在模型目录缺失或为空时自动下载；旧模型保持不动并报告为“过期”，不再静默替换。
- **嵌入模型更新**：记忆设置页可更新过期模型；更新先下载到暂存目录、原子替换，再在后台任务重建全部向量，按钮在刷新后仍保持禁用；中断的运行会被报告并可重试。
- **事件召回拒绝**：事件检索在 top-1 余弦低于 0.80（按 e5 校准）时拒绝整个查询，而不是逐个候选过滤，从而保留匹配查询的次级命中与 BM25 结果。
- **版本更新检测**：设置中心新增并默认打开「首页」，显示当前版本并通过 GitHub Releases 检查更新（缓存 10 分钟）；`GET /api/config/update` 返回最新 tag、发行说明、发布时间与发行页链接，支持 `PURRCAT_GITHUB_TOKEN` 应对私有仓库或接口限流。
- **安装器导航**：每个安装步骤都增加「上一步」按钮；步骤指示器改为带编号圆圈、完成勾选与连接线的流程条。
- **便携安装器**：安装程序从内置 `payload.7z` 安装预构建桌面版，注册 `purrcat` 命令、快捷方式与“应用和功能”项，然后引导下载嵌入模型、配置 LLM 并检查运行时依赖。
- **部署 CLI**：`main.py --check-deps` / `--deploy <item>` 复用安装器的部署探针与安装器，输出 `@@{json}` 行协议并流式打印日志。
- **卸载器**：`PurrCat.exe --uninstall` 删除快捷方式、`purrcat` 命令、注册表项与安装目录，可选删除嵌入模型与 `~/.purrcat`。
- **安装器构建流水线**：`npm run dist:installer` 重建后端、桌面版、payload 归档与便携安装 exe，并断言 `ui/web-minimal` 与九个内置插件存在。
- **文件管理面板**：内置文件面板带 VS Code 风格活动栏，可在彩色网格“文件管理”与可折叠目录树之间切换，支持懒加载分块渲染、标签式独立预览/编辑（文本、代码、Markdown、HTML 可保存）以及拖拽到聊天生成文件引用；目录树默认空，提供“打开文件夹”；聊天中的本地文件链接只打开预览，不影响目录树。
- **Office 预览**：`GET /api/filesystem/office-pdf` 使用本机 LibreOffice，或在 Windows 上通过 COM 调用已安装的 Word/Excel/PowerPoint（并不随包附带）把 `doc/docx/xls/xlsx/ppt/pptx` 转成 PDF 交给 Chromium 查看器；找不到引擎时面板回退到 MarkItDown Markdown。
- **输入框草稿**：聊天输入会把未发送文本镜像到 `localStorage`，刷新页面或切换会话后草稿仍在；仅在发送成功后清空。

### 变更

- **网页搜索提供方**：`Search(route="web")` 改为优先请求 Exa 免费 MCP（`mcp.exa.ai/mcp` 的 `web_search_exa`），仅在 Exa 限流、不可达或无有效结果时回退到 Bing 抓取；结果仍保持 `title` / `url` / `snippet` 结构，Exa 的 highlights 作为摘要。两条路径都先直连，失败后经探测到的本地代理重试。
- **控制台日志**：后端 `print` 输出统一为简洁英文，带 `[Info]` / `[Debug]` / `[Warn]` / `[Error]` 标签，不再包含 emoji 与中文；内部诊断信息统一标记为 `[Debug]`。
- **自动发版**：在 GitHub 发布 Release 或手动运行 `PurrCat Release` workflow 时，会在 `windows-latest` 上执行 `npm run dist:installer` 打包 Windows 便携安装器，并把 `PurrCat-Setup-<version>.exe` 上传到对应 Release；版本号自动从 tag 同步。
- **安装器体验**：改为居中的单列布局与底部分组按钮；浏览选择安装目录后自动补上 `PurrCat`；模型页改为模型名称（默认 `deepseek-flash`）、API Key、接口地址（默认 `https://api.deepseek.com`）三项输入，并支持稍后配置；依赖检查新增 Git 与一键安装；版本显示 1.2.0。
- **本地 API 监听**：后端默认只监听 `127.0.0.1`（需要 Docker 沙盒访问时设置 `PURRCAT_API_HOST=0.0.0.0`），首次启动最多只弹一次 Windows 防火墙提示。
- **插件管理离线 / 删除**：移除内置「插件市场」面板；正式库删除现在发送正确的 `{name}` 载荷，`default` graph 不再被视为内置。
- **合并热重载**：Skill 合并后立即重建内存索引与向量；所有类型的合并响应都会说明无需重启后端（AgentLoop 对新会话生效，UI 插件需刷新页面）。
- **默认 Agent 循环**：系统提示改为注入 `@MEMO5`（最近 5 条短期 memo 加最近 5 条长期事件），而不再只有 5 条短期记录；`on_loop_start` 携带任务启动提示；Memo 检查提示要求及时清理项目记忆；重试时不再注入自动“未满足结束循环条件，已自动打回”消息。
- **Memo 列表追加**：`Memo.add(type="short_term", content=[...])` 现在把整个列表存入一条 memo.json 记录，`@MEMO` 会把列表项摊平成项目符号行。
- **Memo 事件缓存**：`Memo.add(type="event")` 现在同时把事件追加到 30 条容量的 `memo.json` 缓存（主循环与 DAG 一致），`@MEMO` 直接注入缓存事件，仅在缓存为空时回退到事件库。
- **默认 Agent 循环去重**：从 `on_input_received` 移除重复的“任务开始前应当检索记忆…”提示，只在 `on_loop_start` 保留一次。
- **默认范式锁定**：`default.yaml` 由系统维护——启动时若与 `src/agent/system_rules/default.yaml` 不一致则覆盖，保存 API 与 Agent Loop 编辑器拒绝修改，进化工厂拒绝为 `default` 执行创建/升级/合并。
- **固定 AgentLoop**：聊天 AgentLoop 菜单悬浮显示图钉；固定某个循环后写入 `~/.purrcat/paradigms/.pinned`，新会话优先使用它而非默认范式。
- **Bash Docker 错误**：未安装/未启动 Docker 时提示“检测到Docker沙盒没启动，请提醒用户安装或启动桌面版Docker”；缺少镜像/容器时提示“检测到镜像/沙盒容器不存在，请提醒用户部署沙盒”。
- **MCP 测试阶段**：MCP 测试现在严格串行执行 l0 配置/结构 → l1 工具注册与执行 → l2 意图检索，每轮写入 `l0.json` / `l1.json` / `l2.json`；MCP 详情页像 skill 一样在三个阶段的报告间切换。
- **报告布局**：阶段切换器靠右，报告元信息单元格保留左内边距，通过/失败徽章保持自身宽度并右对齐，不再横跨整行。
- **插件管理**：内置进化面板更名为「插件管理」，名称显示在侧栏顶部，并新增刷新按钮重新读取沙盒与当前正式列表。
- **MCP 指南与触发严重级别**：MCP `SKILL.md` 只保留工具开发内容，把交互卡片移到可选的 `references/mcp-apps.md`；MCP 盲测把误触发的负向触发标为 `warn` 而非 `fail`，只有漏掉正向触发才是错误。
- **MCP 合并描述**：沙盒 `mcp_config.json` 现在带 `description` 字段；合并时保留到全局配置，设置卡片会显示它，且不参与进程指纹。
- **MCP SDK v2 升级**：MCP 工厂现在以 Python 3.11+、`mcp[cli]>=2` 和协议级 `Client(mcp)` 自测生成 `MCPServer`（MCP Python SDK v2 / 协议 2026-07-28），不再使用 `_tool_manager`；指南记录无状态请求、`server/discover`、`ToolError`、结构化输出、工具命名与 v1→v2 迁移路径，沙盒镜像升级到 Python 3.11。
- **Skill 串行测试流水线**：skill 测试现在严格串行执行 l0 `SKILL.md` 检查 → l1 触发测试 → l3 skill-eval，并在首次失败时停止；迭代位于 `evals/iterations/iteration-N/`，包含 `l0.json` / `l1.json` / `l3.json` 而非 HTML 报告，并随 skill 合并；构建目标从 `GOAL.md` 移到 `evals/trace_to_skill.json`。
- **skill_eval 三 Agent graph**：l3 现在会预检查 Docker；runner 把执行器轨迹提取到 `iteration-N/trace.md`，并把原始快照复制为 `executor_memory.jsonl`；技能内容评审写 `skill_review.json`，裁判把 `judge_result.json` 写入同一迭代；`iteration` 是 graph 输入，用于拼接提示与路径；`evals[].remark` 提示会透传；每个 Agent 退出前都通过 `file_operation` 验证交付物。
- **进化技能详情**：进行中的技能页现在列出带通过/失败图标的测试记录卡，从加号按钮经确认弹窗启动新测试，并显示 l0/l1/l3 分段报告标签，把后端阶段 JSON 渲染为瑞士风格 HTML 报告；技能的沙盒揭示按钮已移除。
- **l3 实时节点视图**：盲测运行时，l3 标签显示三个 Agent 节点及 RUN/DONE/ERR/KILL 徽章并实时轮询；点击节点会打开该任务的背景任务面板。报告布局现在适配窄框架。
- **按节点任务统计**：任务现在按节点记录 token、墙钟时间与运行次数（`node_stats`，持久化到 `state.json`）；skill-eval 用例只报告执行器节点的用量，而非整个 graph。
- **l1 触发门禁**：l1 现在只在正向触发用例未被唤醒时失败；负向用例误触发记为 `warn`（报告中可见），不再阻塞 l3。
- **默认范式输入 hook**：每次用户输入强制 `search(route="memory")` 改为一段简短提示，要求模型先检查过往经验与本地工具；系统提示现在注入 `purrcat-genui` 技能名称与描述，以及 chrome-devtools MCP 工具名。
- **AgentLoop 校验**：当 `enable` 包含 `main`（或省略）时，`@TASKSPACE` 现在是错误；检查动作始终按 `failed_prompt` 校验。
- **Hook 成功提示**：`file_operation` 仅在失败时注入 `failed_prompt`，不再接受成功提示；`keyword_check` 与 `tool_use_check` 仍支持 `successed_prompt`，`command_run` 不注入任何提示。
- **简化检查语义**：移除 `expect` 字段——检查始终期望成功并使用 `failed_prompt`；`on_tools_executed` 上的 `tool_use_check` 是例外，只注入使用提示。
- **检查 `max_count`**：只有 `on_loop_end` 上的检查动作接受 `max_count`（默认 1）；同一轮达到该失败次数后检查不再阻塞，校验器在其他阶段出现 `max_count` 时告警。
- **按阶段区分工具使用检查**：`tool_use_check` 现在按阶段接受不同参数——`on_tools_executed` 只注入 `successed_prompt`（使用提示），未匹配时静默通过；`on_loop_end` 只接受 `failed_prompt` 与 `max_count`；编辑器隐藏不适用的字段，校验器在设置时告警。
- **通过终端执行命令**：`command_run` 现在把 `command` + `args` 写入共享的持久终端会话，而不是自行 `subprocess`；不再捕获输出或注入成功/失败提示，编辑器中移除 `return_log` / `failed_prompt` / `successed_prompt` / `max_count`，校验器会告警。
- **文件管理终端**：文件管理插件带一个 xterm.js 终端标签，连接到后端持久 PTY 会话（`/api/terminal/ws?session=main`），回放历史并在断线后重连；Agent 的 `command_run` 与手动输入共享同一个 shell。
- **工具使用反馈**：当 `tool_use_check` 匹配且未设置 `successed_prompt` 时，现在会注入 `已检测到工具调用：<name>`（并提及匹配的参数条件），`on_tools_executed` 检查不再静默通过。
- **AgentLoop 阶段重命名**：`on_tool_calling` 重命名为 `on_tools_executed`，文档说明为“本批工具执行之后”；旧名在运行时仍被接受（合并到新阶段），校验器会告警。
- **AgentLoop 时序选项**：hook 的 `delay` 与 `interval` 现在互斥——`delay` 在指定轮数后执行一次，`interval` 重复执行；同时设置是校验错误。
- **AgentLoop 重试默认值**：`loop_end_max_retry` 默认改为 1，且必须 `>= 0`；负数会校验失败。
- **AgentLoop 引用校验**：校验器现在识别运行时的 `@MEMO` / `@MEMO<n>` 与 `@BUDGET` 引用，不再标记为未知。
- **AgentLoop 编辑器**：默认文件项现在在列表中直接提供“恢复默认”操作，特殊引用帮助覆盖所有运行时别名（含 `@MEMO` / `@MEMO<n>`、`@PLAN`、`@BUDGET`、`@TASKSPACE`）。
- **默认 AgentLoop 文件名**：随包默认模板与 `~/.purrcat/paradigms/PARADIGM.yaml` 重命名为 `default.yaml`；旧文件原地迁移一次，旧 `paradigm` 会话绑定解析为 `default`，`POST /api/paradigms/reset` 恢复 `default.yaml`。
- **压缩摘要持久化**：交接摘要只在新系统提示构建完成后写入全局 memo，避免 memo 注入与历史摘要重复；交接提示现在还要求逐字保留关键用户要求与原始会话目标。
- **分支分发预算保护**：上下文用量超过 75% 时拒绝 `BrainStorm(action="create")`，提示 Agent 先执行 `Memo(action="compact")` 再分发分支。
- **项目提示重建**：项目文档仓库块现在属于 `_build_system_prompt`，因此能在记忆压缩与任何提示重建后保留，而不再只在会话创建时追加。
- **会话项目不可变**：会话保持创建时所属项目；跨项目拖拽、`session.moveToProject` 动作与 `PUT /api/sessions/{id}/project` 路由已移除。
- **安装器流程**：源码模式安装（`install.ps1`、git/uv/npm）替换为 payload 解压；向导顺序为语言 → 安装/数据目录 → 安装 → 嵌入模型 → 模型配置 → 运行时检查 → 完成。
- **单一范式模板**：默认 AgentLoop 模板现在只存在于 `src/agent/system_rules/default.yaml`，首次运行种子与读取回退共用它，移除重复字面量；多余的 `exist_check @RULES` 步骤已删除。
- **受管默认 graph**：内置 `default` graph 在启动时逐字节比较，缺失或被修改时从 `src/harness/graph_templates/default/graph.json` 恢复；保存、删除或进化它都会被拒绝，画布显示只读徽章。
- **事件排序**：混合事件检索现在保留加权 RRF 顺序（向量 0.5 / BM25 0.5，`k=10`），不再按余弦重排；均分与之前偏向量调参的通用 BEIR 分数相当，但对 Agent 记忆语料排序更好；返回分数仍是余弦，默认拒绝门使用最佳候选余弦。
- **单一描述字段**：插件清单统一使用一个 `description`；移除 `description-zh` / `description-en` / `desc-zh` 及其上传校验要求。市场不再承诺自动安装依赖，但 `dependency` 仍可供宿主使用。

### 移除

- **纯透传 UI 动作**：从宿主动作总线移除 `chat.interrupt`、`projects.list`、`requests.list` 与 `ref.graphs`；插件现在直接调用 `POST /api/chat/interrupt`、`GET /api/projects`、`GET /api/requests` 与 `GET /api/graphs`。
- **内置 `default` graph**：移除 `graph_templates/default` 及其种子；`BUILTIN_GRAPH_NAMES` 现在只包含 `skill_eval`，其模板种子/只读保护不变。
- **项目 `MEMORY.md`**：移除项目记忆文件、旧 `PROJECT.md` 迁移与文件系统权限特例，改用按项目的 git 文档仓库。
- **定时器服务**：移除 `src/timer/`、`/api/timer` 路由、启动生命周期 hook 与 `timer` 任务来源；后台任务不再支持定时分发。
- **心跳**：移除 `src/agent/heartbeat.py`、`/api/tools/heartbeat` 端点、`heartbeat.json` 种子、`GOAL.md` 与聊天引用选择器中的自托管面板；note 插件现在在页面内自行安排提醒，面板关闭即停止。
- **`@INFO` 引用**：移除 `@INFO` hook 别名、`~/.purrcat/core/info.json` 种子、`GET /api/config/info` 与子 Agent 技能/工作坊块——这是已退役用户信息功能的残留。
- **AgentLoop 顶层 `path`**：从 AgentLoop YAML 移除 `path` 字段；工作区路径来自会话，存在该字段时校验器告警。
- **`command_on` 动作**：移除 `command_on` hook 动作；`command_run`（带 `command` + `args`）是执行命令的唯一方式。
- **MCP `structuredContent` 兜底卡片**：工具消息不再持久化或渲染 `mcp_data`；只有暴露 `ui://` 资源的工具才渲染 MCP App，原始 JSON/表格结果卡片已移除。
- **旧经验库与认知图谱**：移除未使用的 `/api/memory/experiences`、`/api/memory/graph`、`/api/memory/markdown` 与 `/api/memory/graph/relation` 路由，以及 `ExperienceEngine` / `GraphEngine` / `EventEngine`、`RAGSearchTool`、记忆 worker、图谱可视化与 v2 迁移脚本；重建、清理、对账、健康与统计现在只处理 `memory.db` 事件及其向量。

### 修复

- **Edit 报错**：`old_string` 未找到时不再猜测“其他 Agent 改了文件”；多处命中时会列出具体行号。
- **聊天链接**：消息内链接（含 GenUI Markdown）统一由宿主接管，不再让聊天 iframe 跳转；外链与 `/api/*` 预览走内置浏览器，`/agent_vm/*` 文件走文件预览，`javascript:` / `data:` 链接直接拦截。
- **API 端口**：桌面后端默认从 `27182` 开始扫描（回退 `27183`、`27184`…），避开 8000 段的常见本地服务冲突。
- **安装体积显示**：卸载登记项的 `EstimatedSize` 改为安装目录的真实大小，不再写死 1,500,000 KB，Windows 设置不会再给约 590 MB 的安装显示 1.49 GB。
- **卸载入口可见性**：安装器现在始终在 `PurrCat.exe` 同目录写入 `卸载 PurrCat.lnk`，即使未勾选开始菜单快捷方式，也能在安装文件夹里直接找到卸载程序。
- **插件管理删除**：正式库删除请求现在直接发送 `{name}`，不再包在 `data` 里，避免所有 skill / MCP / sensor / graph 卸载校验失败。旧 `default` graph 不再被视为内置，因此会显示删除操作并可移除；只有随包 `skill_eval` graph 保持保护。
- **GenUI 中文对象键**：DSL 词法器现在接受 CJK 标识符，`{名称: ...}` 无需引号即可解析；带引号的键仍然等价。
- **GenUI 分段控件换行**：`SegmentedControl` 标签不再在胶囊内换行；窄容器横向滚动或整体换行，`Row` 可选择换行。
- **GenUI 地图标记提示**：点击标记（圆点或标签）现在会选中它，并在图下详情卡中展示其 `description`，而不再只写回绑定变量；多余的 `N 个地点 · 已连线` 底注已移除。
- **GenUI 徽章尺寸**：`Badge` 现在按文本自适应宽度（`fit-content`），不再在 `Col` 中拉伸成整行宽条，分类标签更紧凑并与周围文字对齐；`Flashcard` 内的徽章跟随其居中布局。
- **GenUI 图表交互**：`Chart`、`ComboChart` 与 `CandleChart` 悬浮时显示参考线与数值提示卡；饼图/环形图扇区悬浮会高亮，并显示类别、数值与占比；鼠标滚轮缩放可视窗口，写回可选的 `$lo` / `$hi` 绑定，联动的 `RangeSlider` 双向跟随。
- **GenUI 表格对齐**：数字单元格现在与表头共用左对齐线（使用等宽数字），不再漂到宽列最右侧。
- **GenUI 彩带动效**：`Celebration` 彩带获得随机尺寸、形状、横向漂移、自旋与 3D 翻转，并沿近似重力的多段路径下落，替代原先统一的竖直下落。
- **GenUI 技能参考**：`purrcat-genui` 将 `SKILL.md` 保留为短索引，把布局、输入、图表、绘图、函数与示例细节移到 `references/*.md`；Markdown 等价组件（Text / Title / List / Table / Code / Math）重新写入文档。
- **MCP 沙盒列表**：插件管理现在同时识别 `mcp_config.json` 与旧版根级 `mcp_server_config.json`（或 `app.py` + `server.py` 组合），旧沙盒重新可见，而不再只显示最新一个。
- **已删除 graph 的任务**：为不存在的 graph 创建的任务现在以 `error` 结束，而不是没有任何节点却静默完成；重置为 `- TODO` 的 Note 卡片会丢弃过期运行记录，从而可再次调度与分发。
- **向量重建正确性**：重建脚本不再丢弃所有事件（`event_id` 映射为批次键），不再在不可重入锁上死锁，写入模型标记时也不再重发 Chroma 拒绝修改的 `hnsw:*` 索引设置。
- **文件预览链接**：文件面板已打开时点击本地文件链接不再把预览清空——宿主在面板已可见时跳过重复的容器挂载链，改为向校验过的 frame 发送消息而不是可能过期的广播列表；若宿主在打开过程中重挂载，插件会通过 `sessionStorage` 恢复上次文件。
- **文件浏览器外壳**：图标改为独立彩色字形，不再垫白色方块；浏览器一次只持有一个项目（打开另一个文件夹会关闭上一个根目录）；侧栏拖拽使用 pointer capture，光标离开 iframe 后不再卡住；切换到浏览器标签时会显式隐藏其原生视图，文件预览不再被遮挡。
- **网页搜索结果**：Bing 对直连返回 CN“国内”索引，会把多实体查询塌缩为首个词的命中（`langgraph 和 crewai 区别` 只返回 LangGraph 页面）；同一查询经境外出口会返回国际索引与正常对比文章。工具现在先直连请求，当查询词覆盖率低于 0.5 时通过本地代理重试（`PURRCAT_SEARCH_PROXY` / `HTTPS_PROXY` / Windows 代理设置 / 常见本地端口）。`ck/a` 跳转链接会解码为真实 URL。

### 移除

- **Command 节点**：移除 `command` graph 节点，因为其跨平台行为不可靠；改用 `agent_loop` 节点执行命令。
- **Cron 工具**：移除 cron 工具及其配置/API、系统时钟传感器与任务页触发器；闹钟改用 Note 时间线。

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
