FILESYSTEM_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "FileSystem",
        "description": (
            "高级文件系统操作工具。\n"
            "目录浏览：list 类似 ls，仅列出单层内容（类型、大小、修改时间），不递归；查看子目录请再次调用并指定其路径。\n"
            "文件级管理：移动/重命名(move)、复制(copy)与安全删除(delete)。\n"
            "强大的代码操作能力：读取(read)、编辑(edit)、复写(write)、文本搜索(search)与文件模式匹配(glob)。\n"
            "read 支持图片：png/jpg/jpeg/gif/webp 在当前模型支持视觉时直接注入对话，否则交由视觉顾问分析；走顾问时可用 content 传入提示词。\n"
            "支持防冲突校验。任何编辑或删除错误均可通过 action='undo' 将文件安全回滚至上一状态。\n"
            "search/glob 会跳过二进制文件与符号链接目录，并在结果中说明跳过数量；glob 只匹配文件，pattern 以 / 结尾会提示改用 list。\n"
            "特殊能力：Read 操作内置了 MarkItDown，你可以直接使用 read 操作读取 .pdf, .docx, .xlsx, .pptx 等富文本和表格文件，它们会被自动解析为 Markdown 文本返回！"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "description": "操作类型。枚举值：list, read, edit, write, search, glob, move, copy, delete, undo",
                    "enum": [
                        "list",
                        "read",
                        "edit",
                        "write",
                        "search",
                        "glob",
                        "move",
                        "copy",
                        "delete",
                        "undo",
                    ],
                },
                "path": {
                    "type": "string",
                    "description": "通用目标文件或目录路径。支持两种格式：\n1. 沙盒路径（以 /agent_vm/ 开头）\n2. 宿主机本地绝对/相对路径。\n适用于 list, read, edit, write, search, glob, move 等绝大多数操作。",
                },
                "destination": {
                    "type": "string",
                    "description": "仅 move 或 copy 操作使用。移动/复制的目标路径（同样支持沙盒路径与本地路径）。",
                },
                "offset": {
                    "type": "integer",
                    "description": "仅 read 文本时使用。起始读取的行号，用于超大文件的分页。默认 0。",
                },
                "limit": {
                    "type": "integer",
                    "description": "仅 read 文本时使用。最大读取行数，默认 2000 行。",
                },
                "old_string": {
                    "type": "string",
                    "description": "仅 edit 使用。要替换的旧文本（须包含足够上下文以确保唯一）。",
                },
                "new_string": {
                    "type": "string",
                    "description": "仅 edit 使用。要替换成的新文本。",
                },
                "replace_all": {
                    "type": "boolean",
                    "description": "仅 edit 使用。是否替换所有匹配项，默认 False。",
                    "default": False,
                },
                "content": {
                    "type": "string",
                    "description": "仅 write 或 read 图片时使用。write 时作为创建/覆盖写入的完整内容；read 图片且走视觉顾问时作为顾问提示词（不传则使用默认描述提示）。",
                },
                "pattern": {
                    "type": "string",
                    "description": "仅 search/glob 使用。search 传入正则（区分大小写，可用 (?i) 忽略大小写；[] 是字符类，{} 是量词语法而非 brace expansion）；glob 传入通配符，** 表示任意层级，不含 / 时匹配任意层级的文件名（区分大小写；支持 {a,b} 展开；[] 是字符类，字面 [ 写成 [[]；反斜杠不是转义符）。",
                },
                "glob": {
                    "type": "string",
                    "description": "仅 search 使用。按相对路径过滤文件，如 **/*.py 或 src/**/*.ts；不含 / 时按文件名匹配任意层级，区分大小写。不传则搜索所有可读文本文件（自动尝试 UTF-8/GB18030）。",
                },
            },
            "required": ["action"],
            "additionalProperties": True,
        },
    },
}
