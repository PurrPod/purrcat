"""Task 工具大模型输入结构"""

TASK_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "Task",
        "description": "统一任务操作工具，支持：1.列出可用 Worker(list_workers) 2.查询当前任务列表(list_tasks) 3.创建任务(add) 4.终止任务(kill) 5.向任务节点注入人工指令(submit_request) 6.查询任务的交互节点列表及状态(get_details) 7.视觉能力(vision)：若系统未开启视觉直注，作为视觉顾问接收图片/视频/音频附件进行分析（前端/矢量图/PPT 错位乱码质检）；若已开启视觉直注（当前模型自身支持视觉），直接读取图片注入对话，无需 prompt。8.默认后台 worker：action=add 省略 executor 时使用内置 default_worker（enable: worker 的 agentloop）；executor 既可以是 graph（worker-team，多 Agent 协作），也可以是 agentloop（worker，单 Agent）。可以先把任务 spec 写成文件并在 prompt 中给出其绝对路径（可选），没有 spec 时 worker 直接按 prompt 执行。",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作类型",
                    "enum": [
                        "list_workers",
                        "list_tasks",
                        "add",
                        "kill",
                        "submit_request",
                        "get_details",
                        "vision",
                    ],
                },
                "name": {
                    "type": "string",
                    "description": "为该任务起一个简短的名称（action=add 时必填）",
                },
                "executor": {
                    "type": "string",
                    "description": "派发单元名称：graph 名（worker-team）或 enable: worker 的 agentloop 名（worker）。用 list_workers 列出可用项（action=add 时可选；省略则使用内置 default_worker）",
                },
                "worker_kind": {
                    "type": "string",
                    "description": "派发单元类型：worker（agentloop）或 worker-team（graph）。同名同时存在于两类时必须指定（action=add 时可选）",
                    "enum": ["worker", "worker-team"],
                },
                "inputs": {
                    "type": "object",
                    "description": "传递给该工作流的入口参数字典，包含图要求的所有必要参数（action=add 时必填）",
                },
                "task_id": {
                    "type": "string",
                    "description": "任务ID（action=kill, submit_request 或 get_details 时必填）",
                },
                "node_id": {
                    "type": "string",
                    "description": "节点ID（action=submit_request 时绝对必填。必须明确指定要向哪个具体的 Agent 节点注入指令，不支持全局广播。注意：[人工干预] 节点只接受人类亲自输入的指令，你没有对其注入的权力——遇到工作流在人工干预节点挂起时，请转告用户到任务面板输入指令）",
                },
                "content": {
                    "type": "string",
                    "description": "追加或提交的具体人工指令内容（action=submit_request 时必填）",
                },
                "attachment_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "仅 action=vision 使用。附件路径数组：视觉直注模式下仅支持图片；视觉顾问模式下支持图片/视频/音频联合分析。支持沙盒路径（以 /agent_vm/ 开头）与宿主机本地路径。",
                },
                "prompt": {
                    "type": "string",
                    "description": "仅 action=vision 且系统未开启视觉直注时使用。视觉顾问的提示词指令，明确告诉顾问要看/听什么、关心哪种问题（如按钮识别/错位/乱码/音视频内容理解）、要建议还是只要描述，prompt 越具体诊断越准。若当前模型已开启视觉直注（vision=true），图片会直接注入对话，无需填写 prompt。",
                },
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
}
