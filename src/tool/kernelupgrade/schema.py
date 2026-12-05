"""KernelUpgrade 工具大模型输入结构 - Agent自主进化沙盒"""

KERNELUPGRADE_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "KernelUpgrade",
        "description": (
            "Agent 的核心自我进化工具，用于在隔离沙盒中创建/升级、合并与测试能力插件。\n"
            "各 type 的用途：\n"
            "- skill：可复用的任务 SOP 文档、技能工具集或组件库；可包含 SKILL.md 与 "
            "scripts/ CLI 工具，适合把反复执行、容易出错的流程或确定性工具固化下来供各个 Agent 复用。\n"
            "- sensor：常驻事件传感器；主动感知外部环境，把事件注入当前会话，并可将 Agent 回复转发到外部渠道。\n"
            "- agentloop：主 Agent 与后台子 Agent 的执行工作流；用 YAML 声明每轮循环各阶段注入什么、"
            "检查什么、如何反馈，从而定制 Agent 的思考与行动流程。\n"
            "- graph：编排后台子 Agent 的固定任务图；用节点与边描述多步骤、可并行的工作流。\n"
            "- ui-plugin：用户与 PurrCat 的交互入口和小型工作空间，"
            "以 iframe 入驻宿主区域。\n"
            "注意：MCP 用于接入外部服务，不在本工具中创建；本地确定性工具请写进 skill 的 scripts/。\n"
            "action 语义：\n"
            "- create：在某 type 的隔离沙盒中搭建全新骨架（再读沙盒内 guide/SKILL.md 或 GUIDE.md 开发）；\n"
            "- upgrade：把正式区中已存在的该 type 对象（必要时连带配置）搬进沙盒再改；\n"
            "- merge：合并沙盒对象；skill/sensor 需用户 Yes/No 审批，"
            "agentloop/graph 校验通过后免审批直接合并；ui-plugin 写完即生效，没有合并审批。\n"
            "- test：代发/直跑架构级测试（skillTrigger+盲测审批、sensor协议体检、"
            "agentloop/graph宿主侧静态三重校验，均免审）；ui-plugin 无架构级测试，需你自行在沙盒自测。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "执行的具体操作",
                    "enum": ["create", "upgrade", "merge", "test"],
                },
                "type": {
                    "type": "string",
                    "description": "要操作的对象类型；各类型用途见工具说明",
                    "enum": [
                        "skill",
                        "sensor",
                        "graph",
                        "agentloop",
                        "ui-plugin",
                    ],
                },
                "target": {
                    "type": "string",
                    "description": (
                        "目标对象。一般为名字。特殊情形：\n"
                        "- action='merge'/'test' 填沙盒前缀 'uuid/名字'（skill / sensor / graph / agentloop 均如此），"
                        "用于唯一定位要合并/测试的沙盒对象。\n"
                        "- action='create'/'upgrade'：type='ui-plugin' 填插件 id（小写字母/数字/-/_）。"
                    ),
                },
            },
            "required": ["action", "type", "target"],
            "additionalProperties": False,
        },
    },
}
