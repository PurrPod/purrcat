"""嵌入模型完整性判定与配置读取（SPEC-015）。"""

from __future__ import annotations

import json

import numpy as np

from src.utils import embedding_manifest, local_embedding


def test_model_dir_complete_requires_tokenizer_onnx_and_tag(tmp_path):
    assert embedding_manifest.is_model_dir_complete(str(tmp_path)) is False

    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    assert embedding_manifest.is_model_dir_complete(str(tmp_path)) is False

    onnx_dir = tmp_path / "onnx"
    onnx_dir.mkdir()
    (onnx_dir / "model.onnx").write_bytes(b"model")
    assert embedding_manifest.is_model_dir_complete(str(tmp_path)) is False

    embedding_manifest.write_model_tag(str(tmp_path))
    assert embedding_manifest.is_model_dir_complete(str(tmp_path)) is True


def test_model_dir_with_stale_tag_is_incomplete(tmp_path):
    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    (tmp_path / "onnx").mkdir()
    (tmp_path / "onnx" / "model.onnx").write_bytes(b"model")
    (tmp_path / embedding_manifest.TAG_FILE).write_text("old-model", encoding="utf-8")

    assert embedding_manifest.is_model_dir_complete(str(tmp_path)) is False


def test_model_dir_state_separates_missing_partial_and_outdated(tmp_path):
    assert embedding_manifest.model_dir_state(str(tmp_path)) == "missing"

    (tmp_path / embedding_manifest.TAG_FILE).write_text("old-model", encoding="utf-8")
    assert embedding_manifest.model_dir_state(str(tmp_path)) == "outdated"

    embedding_manifest.write_model_tag(str(tmp_path))
    assert embedding_manifest.model_dir_state(str(tmp_path)) == "partial"

    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    (tmp_path / "onnx").mkdir()
    (tmp_path / "onnx" / "model.onnx").write_bytes(b"model")
    assert embedding_manifest.model_dir_state(str(tmp_path)) == "current"


def test_expected_files_merges_profile_and_shared():
    files = embedding_manifest.expected_files({"onnx/model.onnx": "abc"})

    assert files["onnx/model.onnx"] == "abc"
    assert files["tokenizer.json"].startswith("0b44a9d7")
    assert "config.json" not in files


def test_prefix_helpers_apply_query_and_passage_prefix():
    assert local_embedding._add_prefix("a", "query: ") == "query: a"
    assert local_embedding._add_prefix(["a", "b"], "passage: ") == [
        "passage: a",
        "passage: b",
    ]


def test_resolve_sources_prefers_endpoint_then_env_then_defaults():
    assert embedding_manifest.resolve_sources("https://mirror", "https://env") == [
        "https://mirror"
    ]
    assert embedding_manifest.resolve_sources(None, "https://env") == [
        "https://env",
        "https://hf-mirror.com",
        "https://huggingface.co",
    ]


def test_rank_sources_orders_by_latency_and_keeps_unreachable_last():
    latencies = {"slow": 0.8, "fast": 0.1, "down": None}

    ranked = embedding_manifest.rank_sources(
        ["slow", "down", "fast"], probe=lambda source: latencies[source]
    )

    assert ranked == ["fast", "slow", "down"]


def test_select_sources_uses_configured_source_without_probing():
    probed = []

    def _probe(source):
        probed.append(source)
        return 1.0

    assert embedding_manifest.select_sources("https://mirror", None, _probe) == [
        "https://mirror"
    ]
    assert embedding_manifest.select_sources(None, "https://env", _probe) == [
        "https://env",
        "https://hf-mirror.com",
        "https://huggingface.co",
    ]
    assert probed == []


def test_select_sources_ranks_defaults_by_probe():
    def _probe(source):
        return 0.2 if source == "https://huggingface.co" else 0.9

    assert embedding_manifest.select_sources(None, None, _probe) == [
        "https://huggingface.co",
        "https://hf-mirror.com",
    ]


def test_read_max_seq_length_falls_back_on_invalid_value(tmp_path):
    (tmp_path / "sentence_bert_config.json").write_text(
        json.dumps({"max_seq_length": "oops"}), encoding="utf-8"
    )
    assert embedding_manifest.read_max_seq_length(str(tmp_path), 512) == 512

    (tmp_path / "sentence_bert_config.json").write_text(
        json.dumps({"max_seq_length": 128}), encoding="utf-8"
    )
    assert embedding_manifest.read_max_seq_length(str(tmp_path), 512) == 128


def test_mean_pool_ignores_padding():
    outputs = np.array([[[1.0, 2.0], [3.0, 4.0], [99.0, 99.0]]], dtype=np.float32)
    mask = np.array([[1, 1, 0]], dtype=np.int64)

    pooled = local_embedding.mean_pool(outputs, mask)

    assert pooled.shape == (1, 2)
    assert np.allclose(pooled, [[2.0, 3.0]])


def test_choose_output_name_prefers_last_hidden_state():
    assert local_embedding.choose_output_name(["token_embeddings"]) == (
        "token_embeddings"
    )
    assert (
        local_embedding.choose_output_name(["last_hidden_state", "other"])
        == "last_hidden_state"
    )
