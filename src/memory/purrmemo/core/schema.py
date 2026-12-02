"""事件检索共享的常量（SPEC-049 / SPEC-059）。"""

# 混合检索第一阶段的候选池大小
CANDIDATE_LIMIT = 200
# 向量检索命中阈值（含边界）
MIN_VECTOR_SCORE = 0.30
# 事件检索默认阈值：e5-small 余弦分布集中高位，0.80 在三套中英文语料上
# 不损失 R@10，同时显著减少无关候选
MIN_EVENT_VECTOR_SCORE = 0.80
# 事件混合检索的 RRF 常数，仅用于合并候选与截断
RRF_K = 60
# 事件检索的加权 RRF：向量权重 0.5 / BM25 0.5，k=10（SPEC-042 实测）
EVENT_RRF_K = 10
EVENT_RRF_VECTOR_WEIGHT = 0.5
