# SPEC-054 UI 插件开发手册（KernelUpgrade 随插件分发）

## 背景

极简模式界面插件的契约集中在 `docs/plugins/ui-plugin.md`，但打包产物不含 `docs/`，Agent 在
「帮我做一个面板插件」时缺少可落地的手册。原先 `KernelUpgrade(type="ui-plugin")` 在工具返回里
注入一整篇动态指南，内容与代码耦合、篇幅长且无法按模块取用。改为：手册作为静态目录随插件
骨架一起拷进沙盒，Agent 就地按索引阅读。

## 行为

- 手册源目录 `src/evolve/ui_plugin/skill/`：
  - `SKILL.md`：插件目录、`slot.area` 选择、`plugin.json` 字段、通信信封、前端硬约束、设计与排版、
    可选后端、自检清单，以及「要实现什么功能 → 读哪个 API 参考」的索引。
  - `references/`：按模块拆分为 `session.md` / `config.md` / `files.md` / `container.md` /
    `plugin.md` / `browser.md` / `events.md`，各自只放对应 `actionId` 与事件。
  - `templates/`：`libraries/minimalist/` 与 `libraries/vercel/` 两套内置组件库（含各自的 `SKILL.md`、
    token CSS、`components/` 与 `preview/`），以及 `backend/server/server.js` 后端骨架参考。
- `KernelUpgrade(action="create", type="ui-plugin")`：生成 `agent_vm/ui-plugin/<id>/` 的
  `plugin.json` 与 `index.html` 后，把手册整体拷到 `<plugin_dir>/guide/`，返回文本只给路径与本次目标，
  不再内联整篇指南。
- `KernelUpgrade(action="upgrade", type="ui-plugin")`：把已安装插件搬进沙盒根后同样刷新 `guide/`；
  源已在沙盒根时只补手册。
- 手册不再进入 `src/utils/builtin_skills/`，`sync_builtin_skills()` 不会把它同步到 `~/.purrcat/skills/`。
- 删除 `src/evolve/ui_plugin/prompts.py` 与 `guide_generator.py`，工厂不再生成动态指南。
- 手册不描述 user / sandbox / builtin 三类落地位置：KernelUpgrade 产出的插件都在沙盒根。
- `docs/plugins/ui-plugin.md` 顶部改为指向 `guide/`，docs 继续作为权威契约。

## 验收标准

- [ ] AC-1：create 后插件目录含 `plugin.json`、`index.html` 与 `guide/SKILL.md`；
      返回文本包含 `guide/SKILL.md`、当前区域与本次目标。
- [ ] AC-2：`SKILL.md` 含 API 索引，覆盖 7 个模块的 `references/*.md`，且每个参考文件存在。
- [ ] AC-3：`templates/libraries/minimalist` 与 `templates/libraries/vercel` 均含 `SKILL.md`、
      `colors_and_type.css` 与 `components/index.json`；`templates/backend/server/server.js` 保留 `ready` 握手。
- [ ] AC-4：upgrade 会把插件拷到沙盒根，并补齐/刷新 `guide/`；源已在沙盒时也能补手册。
- [ ] AC-5：`src/utils/builtin_skills/` 不再包含该手册；`sync_builtin_skills()` 行为不变。
- [ ] AC-6：`docs/plugins/ui-plugin.md` 与 `CHANGELOG.md` 同步说明新分发方式。

## 非目标

- 不改宿主 `src/host/*.ts`、`assets/host.js` 与 `callAction` 契约本身。
- 不把 `docs/plugins/ui-plugin.md` 全文搬进手册，避免双份契约漂移。
- 不新增 `KernelUpgrade` 的测试/合并动作；ui-plugin 仍是写完即生效。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_ui_plugin.py` | AC-1 ~ AC-4 |
| L0 | `tests/l0/test_initial.py` | AC-5 |

## 风险与回滚

- 手册与 docs 可能漂移：手册只写流程与红线，细节以 `references/` 和 docs 为准，改契约时两处同时更新。
- `guide/` 会被当成插件静态资源一起分发；交付前可删除，不影响插件运行。
- 回滚：删除 `src/evolve/ui_plugin/skill/`、恢复 `prompts.py` / `guide_generator.py` 与工厂内联指南，还原测试与文档。
