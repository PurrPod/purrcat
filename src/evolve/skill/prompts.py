"""skill 提示词模板：GUIDE 文案与盲测期望输出拼接。"""

"""
Skill 指南生成器模块 (evolve/skill/guide_generator.py)
单文件指南：覆盖创建、升级、串行测试与提交全流程。
"""


def build_skill_guide(skill_name: str, goal: str = "") -> str:
    goal_section = f"\n> 🎯 **本次构建目标**：{goal}\n" if goal else ""
    return f"""# {skill_name} 技能工厂指南 (GUIDE)

本指南覆盖创建、升级、测试与提交全流程，动手前请先通读。
{goal_section}
## 1. 目录结构（渐进式披露）

不要把所有内容塞进一个文件：系统启动时只加载元数据，触发时加载 SKILL.md，需要时才加载附件。

* `./SKILL.md`：(必须) 核心指令，≤500 行 / 5000 tokens。超长内容拆到 references/ 并在文中注明相对路径。
* `./references/`：(可选) 大篇幅参考材料。
* `./templates/`：(可选) 输出模板、脚手架等大块文本；SKILL.md 用相对路径引用，不要贴回正文。
* `./scripts/`：(可选) 可复用的 Python/Bash CLI 脚本；需要出现在进化工厂工具面板时，在 `./scripts/tools.json` 注册（见第 3 节）。
* `./evals/evals.json`：(必须) Trigger 与盲测用例配置。
* `./evals/files/`：(可选) 测试附件。
* `./evals/iterations/`：(测试产物) 每次测试自动生成 `iteration-N/`，随技能合并进入正式库。
* `./evals/trace_to_skill.json`：(系统维护) 构建目标与来源会话 Token 快照。

## 2. SKILL.md 编写标准

顶部 YAML Frontmatter，`description` 承担技能能否被触发的全部责任：

```yaml
---
name: {skill_name}
description: 1-200 字符，祈使句，描述用户意图而非底层实现，明确列出边缘场景。
---
```

l0 会硬校验以下规则，任一项不通过测试会直接终止：

* `name` 仅允许小写字母、数字与连字符，不超过 64 字符，且必须与技能目录名一致。
* `description` 必须存在，长度 1-200 字符。
* `SKILL.md` 全文不超过 500 行与 5000 tokens。

指令最佳实践：
* **面向过程**：写具体 Checklist（1.读取 schema 2.Join 客户表 3.聚合输出），不要只写目标。
* **提供默认解**：明确默认用什么工具/路径。
* **模板化输出**：要求特定格式时直接给出 Markdown/JSON 模板。
* **解释 Why**："Do X because Y tends to cause Z" 比死板的 ALWAYS/NEVER 更可靠。
* **Gotchas**：把踩过的坑全部沉淀到 `## Gotchas` 章节，这是技能最有价值的部分。

写完后对照第 5 节的 L3 审查口径逐项自检：内容审查员会按通用性、文件结构、表达清晰度打分，并检查注册脚本的 `--help` 与 SKILL.md 描述是否一致。

## 3. scripts 工具（可选）

`scripts/` 不是必备项，但不要把“写脚本”只理解成“反复执行的逻辑才写”。**工具类逻辑也适合固化成脚本**：解析文件、格式转换、渲染 PDF、校验数据、调用外部 API 的薄封装——只要下一次任务还会重写同一个函数，就值得放进 `scripts/`，降低每次任务临时写工具函数的成本。一次性探索、需要判断取舍的编排，仍留在 SKILL.md / Agent。

### 3.1 CLI 契约

* 输入全部从命令行参数读取；不要写死宿主路径，也不要假设当前工作目录之外还有文件。
* `--input` / `--output` 只是示例，选项名按工具语义自定义（如 `--my-option`、`--page-size`）；l2 只检查 `--help` 是否列出参数，不限定参数名。
* 推荐用 `--flag` 形式；位置参数也能用，但 l2 的参数提取是启发式的，位置参数可能只出现在 usage 行，建议同时在 `--help` 里补一行说明。
* stdout 只输出一个 JSON 对象，日志写 stderr；不要用 `print()` 输出调试信息。
* 成功 `exit 0`；失败 `exit 非 0`，并输出 `dict(ok=False, error=...)` 形状的 JSON。
* 不要把密钥写进脚本，从环境变量读取。
* 每个注册脚本必须支持无参数 `--help`，输出 usage、简短说明和参数列表；`--help` 必须在导入重依赖、联网或写文件之前返回，保证不安装依赖也能运行。

### 3.2 最小 Python 模板

```python
import argparse
import json
import sys


def build_parser():
    parser = argparse.ArgumentParser(description="一句话说明工具做什么")
    parser.add_argument("--input", required=True, help="输入文件路径")
    parser.add_argument("--output", required=True, help="输出文件路径")
    return parser


def main():
    args = build_parser().parse_args()
    try:
        # 重依赖放在 parse_args 之后导入，保证 --help 无依赖可运行
        from some_heavy_lib import convert
        result = convert(args.input, args.output)
    except Exception as exc:
        print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        return 1
    print(json.dumps(dict(ok=True, output=args.output, result=result), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

关键点：`parse_args()` 会先处理 `--help`；`some_heavy_lib` 必须放在 `parse_args()` 之后导入，这样 l2 只跑 `--help` 时不需要安装依赖。

### 3.3 输出与错误

* 成功输出一个 JSON 对象，至少包含 `ok: true` 和结果字段；二进制产物返回路径与元数据。
* 失败输出 `ok: false`，并给出可读的 `error`；退出码非 0。
* 中文用 `ensure_ascii=False`，避免转义成难读的 `\\uXXXX`。
* 不要在 stdout 混入进度条、警告或调试日志；这些都走 stderr。

### 3.4 依赖处理

* 优先只用标准库。
* 必须用第三方库时，在技能根目录声明 `requirements.txt` 或 `pyproject.toml`，并在 SKILL.md 写清安装/运行方式（例如 `uv run --with <pkg> python scripts/foo.py ...`）。
* 重依赖一律延迟到 `parse_args()` 之后导入；l2 不会替你安装依赖，也不会执行真实任务。

### 3.5 注册表

如果希望脚本出现在进化工厂的「CLI 工具」面板，并被 l2 测试检查，需要在 `scripts/tools.json` 注册。`tools` 里写 `scripts/` 下的文件名（相对 `scripts/`），不要写绝对路径：

```json
{{
  "schema_version": 1,
  "tools": ["render_paper.py", "parse_material.py"]
}}
```

未注册的脚本按内部辅助处理，不进入工具面板；没有 `scripts/` 或没有注册表都不影响测试 / 合并。

### 3.6 SKILL.md 里怎么写

在 SKILL.md 增加 `## CLI 工具` 小节，至少写：

* 脚本路径与一句话用途；
* `--help` 命令；
* 一次最小调用示例（参数用占位符，不要写真实用户路径）；
* 输出 JSON 的字段说明。

示例：

```text
## CLI 工具

- `python scripts/render_paper.py --help`
- `python scripts/render_paper.py --input <md> --output <pdf>`
- 成功输出 `dict(ok=True, output=<pdf>, pages=<n>)`
```

l3 的内容审查员会把 `--help` 与这段描述对照，检查是否一致。

### 3.7 l2 / l3 怎么检查

* l2 只运行 `--help`，检查 usage 和参数说明；缺少 usage 或参数只记 `warnings`，`--help` 完全无法运行才判失败。
* l3 内容审查员运行 `--help`，检查脚本能否启动、用法/参数是否与 SKILL.md 描述一致；不跑真实任务。
* QA 裁判再结合执行工人的轨迹，判断工具在实际任务中是否被正确调用、是否可用。

## 4. evals.json 测试用例铁律

⚠️ `evals` 数组**只能写 1 个盲测用例**（后台盲测仅运行单用例，多用例只会浪费资源）。

`triggers` 数组为激发测试用例（建议 5-10 个）：
* **正例 (should_trigger=true)**：正式请求、口语、缩写、隐藏在多步长对话中的复杂意图。
* **反例 (should_trigger=false)**：包含技能关键词但实际不需要该技能处理的请求（如对 CSV 分析技能，"帮我写一个读取 CSV 的 Python 脚本"是写代码不是分析数据）。

`evals` 盲测用例的字段：
* `prompt`: 模拟用户的真实请求。**必须自包含**——从第一条消息开始就写明本次任务所需的全部信息（目标、输入、期望格式）。**严禁**设计任何需要用户中途提供输入、确认或交互的流程。
* `files`: 附件相对路径数组（先放入 `evals/files/`）；prompt 中只用文件名，**严禁绝对路径**。
* `expected_output`: 人类可读的成功标准。
* `assertions`: 可验证的硬性断言（如"输出包含3个公式"），禁止模糊断言（如"输出得很好"），也不要规定一字不差的短语。
* `remark`: 可选备注，提示裁判用哪些已有工具/skill 观察效果、运行哪些测试文件；裁判会读取并按备注优先验证。

```json
{{
  "skill_name": "{skill_name}",
  "triggers": [
    {{"query": "我的表格销售额好像算错了，帮我查查", "should_trigger": true}},
    {{"query": "怎么用 Python 把这个表格文件转换格式？", "should_trigger": false}}
  ],
  "evals": [
    {{
      "id": "basic_test_1",
      "prompt": "（自包含的模拟用户请求，只用附件文件名）",
      "files": ["evals/files/示例附件.txt"],
      "expected_output": "人类可读的预期结果描述",
      "assertions": ["输出的 JSON 文件格式必须合法"],
      "remark": "可用 python 运行 outputs/check.py 验证；也可用已有 csv 技能对比结果"
    }}
  ]
}}
```

## 5. L3 审查口径（提交前自检）

l3 的内容审查员只看技能文件本身，QA 裁判再结合执行轨迹与产出复核。提交前按本节逐项自检，不要等 l3 跑完才发现问题。

### 5.1 内容审查员（只读技能文件）

按 0-10 分打分，`overall_score` 取通用性、文件结构、表达清晰度三项平均；`scripts` 不参与总分，但问题会写入 `issues`。审查员输出 `generality` / `structure` / `clarity` 三个维度分，以及 `scripts.tools[].help_ok` / `usage_ok` / `description_matches` 与 `issues`。

| 维度 | 审查员会看什么 | 写作要求 |
| --- | --- | --- |
| 通用性 | 是否解决一类问题，而不是只对 `evals` 里的单用例过拟合 | 写通用流程与边界；禁止硬编码某个用例的输入、文件名或答案 |
| 文件结构 | 脚本是否在 `scripts/`、模板是否在 `templates/`、参考资料是否在 `references/`；SKILL.md 是否用相对路径引用，而不是全部堆在正文 | 大段模板或资料拆出去，正文只留索引与关键步骤 |
| 表达清晰度 | 是否说清「做什么、需要什么、什么时候用、什么时候不该用」 | 开头写明适用/不适用场景，步骤写清输入与前置条件 |
| 脚本工具（可选） | `scripts/tools.json` 注册的每个脚本：文件存在；`python -B scripts/<tool> --help`（`.sh` 用 `bash`，10 秒超时）能启动并输出 usage 与参数说明；用途、参数与 SKILL.md 中该工具的说明一致 | 每个注册脚本在 SKILL.md 有对应小节；`--help` 不依赖重依赖、不联网、不写文件；帮助文本与描述保持一致 |

没有 `scripts/` 或没有注册表时，审查员记 `provided=false` 且不扣分；一旦注册，`--help` 失败、usage/参数缺失、SKILL.md 没有对应说明或明显矛盾都会记为 issue。

### 5.2 QA 裁判（结合轨迹与产出）

会检查什么：
- 逐条核对 `assertions` 与实际产出，给出每条断言的通过情况与整体通过率。
- 判断技能是否存在误导：指令与事实不符、遗漏关键前置条件、引导错误工具或路径、诱导编造结果。
- 阅读工人轨迹，判断执行过程是否遵循 SOP、是否出现与技能描述矛盾的行为。
- 检查注册 CLI 工具在实际任务中是否被正确调用、是否真的可用；断言没有要求使用工具时，未使用不会直接判失败，但可用性问题仍会记录。
- 最终写入 `judge_result.json`，关键字段为 `assertion_results`、`misleading`、`tool_usability`。

### 5.3 提交前自检

- [ ] 技能解决一类问题，而不是只对唯一盲测用例生效。
- [ ] `scripts/`、`templates/`、`references/` 各归其位，SKILL.md 用相对路径引用。
- [ ] 写清适用场景、不适用场景、输入与前置条件。
- [ ] 每个注册脚本都有 SKILL.md 说明，且 `python -B scripts/<tool> --help` 能输出一致的 usage 与参数。
- [ ] 指令与事实一致，没有遗漏前置条件、错误工具/路径或诱导编造结果的表述。
- [ ] 长 SOP / 大段模板已拆到 `references/` 或 `templates/`，正文保持精简。

## 6. 串行测试流程（l0 → l1 → l2 → l3）

须调用 `KernelUpgrade(action="test", type="skill", target="工作区uuid/{skill_name}")` 发起，系统严格串行执行：

1. **l0 格式校验（免审，失败即终止）**：检查 `SKILL.md` 的 `name` / `description` 是否存在、格式与字数是否合理，正文是否超行数 / 超 token。
2. **l1 Trigger 激发测试（免审，正例失败即终止）**：把沙盒技能作为影子节点注入真实检索，按 `triggers` 逐条统计；正例必须全部唤醒，任一正例未唤醒即失败；反例被唤醒只记 warning，不阻断后续阶段。
3. **l2 CLI 工具检查（免审，有注册表时失败即终止）**：读取 `scripts/tools.json`，对每个注册脚本运行无参数 `--help`，检查能否输出 usage、简短说明和参数列表；缺少 usage 或参数只记 warning，`--help` 完全无法运行才判失败。没有 `scripts/` 或没有注册表时跳过，不报错。
4. **l3 skill-eval 盲测（需用户批准，派发前检查 Docker）**：批准后触发内置 `skill_eval` 图，在隔离环境运行 `evals` 用例。图内依次由三个 Agent 协作：执行工人完整跑完任务并留下 `trace.md` 与 `summary.txt`；内容审查员**不看运行结果**，只审阅技能文件本身，并运行注册脚本的 `--help` 检查脚本是否可用、帮助文本与 SKILL.md 描述是否一致，产出 `skill_review.json`；QA 裁判阅读轨迹与产出，核对断言、判断技能是否存在误导，并检查技能提供的 CLI 工具在实际任务中是否被正确调用、是否可用，产出 `judge_result.json`（含 `tool_usability`）。l3 不设通过 / 失败门禁，跑完即结束；本地无 `skill_eval` 图或 Docker 不可用时会自动跳过。

每次测试都会创建 `evals/iterations/iteration-N/`：

* `l0.json`、`l1.json`、`l2.json`、`l3.json`：每个测试单元一个 JSON，包含该阶段全部检查项、用例与结果；前序阶段失败时后续 JSON 不存在。
* 不再生成 `report.html`、`trigger_result.json`、`eval_result.json`、`benchmark.json`。
* l3 的执行轨迹与产出位于 `iteration-N/eval-<id>/with_skill/`；`l3.json` 同时内嵌内容审查与裁判 JSON。
* 迭代目录会随技能合并一起进入正式库。

## 7. 升级迭代诊断 (Eval-driven)

* **l0 失败**：按 `l0.json` 的 `checks` 与 `errors` 修正 frontmatter 字段或压缩篇幅。
* **l1 正例未唤醒**：读 `l1.json` 的 `cases` 与语义竞争者，修改 `description` 划清边界。反例被唤醒只是 warning，可继续 l3，但也建议收紧边界，避免技能在不相关请求上误触发。严禁为了让单个用例 Pass 而硬编码特定关键词（防过拟合）。
* **l3 结果**：读 `l3.json` 的 `summary` / `cases` 与 `trace.md`。通过率低时从 trace 找通用性根因；stddev 高说明指令存在歧义，收紧措辞、增加具体示例。
* **保持精简**：规则不是越多越好，通过率停滞时尝试删除冗余指令；重复出现的辅助代码提取到 `scripts/`。

## 8. 提交合并

**l0、l1 与 l2 必须通过（l2 在没有 scripts 时自动跳过）；l3 需完成或明确跳过。** 没有 `scripts/` 不影响合并。之后调用 `KernelUpgrade(action="merge", type="skill", target="uuid/{skill_name}")` 申请合并审批（uuid 为沙盒目录名）。严禁在未运行测试的情况下直接申请合并。
"""


def build_expected_output_prompt(expected: str, assertions: list) -> str:
    """构造盲测用例的预期结果与断言清单（拼接顺序固定）。"""
    return (
        f"【预期结果】\n{expected}\n\n【硬性断言检查清单(Assertions)】\n"
        + "\n".join([f"- {a}" for a in assertions])
    )
