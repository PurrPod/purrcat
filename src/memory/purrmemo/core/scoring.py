"""事件检索的纯打分逻辑（SPEC-049）。"""

from __future__ import annotations

from .schema import RRF_K


def reciprocal_rank_fusion(
    vector_results, bm25_results, k=RRF_K, top_k=5, vector_weight=0.5
):
    """RRF 倒数排名融合。

    :param vector_results: 列表，包含 {'id': 'xxx', 'data': {...}, 'score': 0.8}
    :param bm25_results: 列表，包含 {'id': 'xxx', 'data': {...}, 'score': 15.2}
    :param vector_weight: 向量一路的权重，BM25 取 1 - vector_weight
    """
    bm25_weight = 1.0 - vector_weight
    fused_scores = {}
    fused_data = {}

    for weight, result_list in (
        (vector_weight, vector_results),
        (bm25_weight, bm25_results),
    ):
        for rank, item in enumerate(
            sorted(result_list, key=lambda x: x["score"], reverse=True)
        ):
            item_id = item["id"]
            fused_scores[item_id] = fused_scores.get(item_id, 0) + weight / (
                k + rank + 1
            )
            fused_data[item_id] = item["data"]

    reranked = [
        {"id": item_id, "data": fused_data[item_id], "rrf_score": score}
        for item_id, score in sorted(
            fused_scores.items(), key=lambda x: x[1], reverse=True
        )
    ]

    return reranked[:top_k]


def similarity_from_distance(distance: float) -> float:
    """ChromaDB 余弦距离转相似度。"""
    return 1.0 - distance
