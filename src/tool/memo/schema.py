MEMO_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "Memo",
        "description": (
            "统一记忆工具：写入事件/用户画像/短期记忆，检索事件库，删除记录。"
            "事件记忆不仅给自己看，也给其他 Agent 看，必须脱离原会话仍可理解。"
            "id、来源、时间、哈希与索引全部由系统生成。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["add", "search", "delete", "compact", "get_budget"],
                    "description": (
                        "操作类型：add=写入记忆，search=检索事件，delete=删除记录，"
                        "compact=提前进入记忆总结循环，"
                        "get_budget=返回当前上下文占用率（≥70% 时含收尾警告）"
                    ),
                },
                "type": {
                    "type": "string",
                    "enum": ["event", "user_profile", "short_term"],
                    "description": (
                        "记忆类型（action=add 时必填）："
                        "event=客观事件、经验与结论，长期保存并参与检索；"
                        "user_profile=用户长期画像，主语必须是“用户”，"
                        "只记录用户本人的长期稳定身份、偏好与习惯；"
                        "其它记忆不要写入用户画像库；只做全量读取、不参与检索；"
                        "short_term=短期工作记忆，仅跨轮次临时衔接，不写入长期库。"
                    ),
                },
                "content": {
                    "anyOf": [
                        {"type": "string"},
                        {"type": "array", "items": {"type": "string"}},
                    ],
                    "description": (
                        "记忆正文（action=add 时必填），可以是单条字符串或字符串数组。"
                        "event 一条一件、不超过 60 字：要写清在什么场景下做了什么具体的事、"
                        "结果或结论，不能泛泛而谈；这条记忆会给其他 Agent 看，"
                        "必须让没看过原会话的人也能理解；"
                        "user_profile 一句一条、不超过 40 字、主语是“用户”，"
                        "只写用户本人的长期稳定信息，其它记忆不要写入用户画像库；"
                        "short_term 写交接摘要。"
                    ),
                },
                "record_id": {
                    "type": "string",
                    "description": "记录 ID（action=delete 时必填），形如 evt_xxx 或 prf_xxx。",
                },
                "query": {
                    "type": "object",
                    "description": (
                        "搜索参数（action=search 时使用）。不传则返回最近三次缓存记忆；"
                        "传了必须提供 prompt。只检索事件库。"
                    ),
                    "properties": {
                        "prompt": {
                            "type": "string",
                            "description": (
                                "检索词；mode=date 时填写日期或日期+分钟"
                                "（YYYY-MM-DD / YYYY-MM-DD HH:MM）；"
                                "mode=regex 时填写正则表达式"
                            ),
                        },
                        "top_k": {
                            "type": "integer",
                            "description": "返回结果数量，默认 5",
                        },
                        "mode": {
                            "type": "string",
                            "enum": ["hybrid", "semantic", "bm25", "regex", "date"],
                            "default": "hybrid",
                            "description": (
                                "检索方式：hybrid=向量+FTS 融合（默认），"
                                "semantic=仅语义，bm25=仅关键词，"
                                "regex=把 prompt 当作正则表达式（忽略大小写），"
                                "date=把 prompt 当作日期（可精确到分钟），"
                                "列出当天截至该时间的事件"
                            ),
                        },
                    },
                },
            },
            "required": ["action"],
        },
    },
}
