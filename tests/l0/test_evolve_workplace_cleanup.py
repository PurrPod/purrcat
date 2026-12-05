"""合并成功后的沙盒清理。"""

from src.evolve.common.paths import remove_workplace_dir


def test_remove_workplace_dir_removes_uuid_workspace(tmp_path):
    root = tmp_path / "graph_workplace" / "abc"
    (root / "demo").mkdir(parents=True)
    (root / "demo" / "graph.json").write_text("{}", encoding="utf-8")

    remove_workplace_dir(str(root))

    assert not root.exists()


def test_remove_workplace_dir_refuses_non_workplace_path(tmp_path):
    root = tmp_path / "keep"
    root.mkdir()

    remove_workplace_dir(str(root))

    assert root.exists()
