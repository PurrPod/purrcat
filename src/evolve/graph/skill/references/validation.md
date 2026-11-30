# 校验与合并

## 校验脚本（格式 / 功能 / 关键词汇）

沙盒内置自测脚本 `evals/validate.py`，做三重校验：

- **格式**：`graph.json` 可解析；顶层为对象；`name` 与文件夹名一致；`description` 非空。
- **关键词汇**：每个节点的 `type` 必须属于白名单（已废弃类型直接判错）；节点 `id` 唯一。
- **功能**：边的 `source`/`target` 必须指向已定义节点；端口名与类型匹配性复核（动态端口仅告警）；
  检出**孤立节点**（既无连边又无 trigger，开局不会执行）；`global_schema` 必填键与 `task_input` 声明的一致性。

```bash
cd /agent_vm/graph_workplace/<uuid>/<name>
uv run evals/validate.py
```

结论写入 `evals/outputs/validation.json`。**有 ❌（error）项一律不许提交合并**，⚠️（warn）项按需处理。

报告会**逐条打印全部校验项**（编号 + `✅ PASS` / `❌ FAIL` / `⚠️ WARN` + 明细），不只列失败项，末尾附「通过 N/M」统计——
所以无需再自写补充校验脚本兜底；以本脚本输出为准即可。

## 提交合并

校验全绿后调用 `KernelUpgrade(action="merge", type="graph", target="uuid/<name>")` 申请合并审批
（uuid 为沙盒目录名）。批准后系统会：

1. 把整个 `<name>/` 文件夹拷贝到正式目录 `~/.purrcat/graph/`；
2. Git 提交版本记录，落盘即被后续任务读取（热更新，无需重启）。

合并前系统会**宿主侧重跑同一套校验**（防止篡改脚本），有错直接拒绝——所以务必先自查再申请。
