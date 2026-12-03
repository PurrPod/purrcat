import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid

from src.utils._fs import write_json_atomic
from src.utils.config import PROJECT_INDEX_PATH, PROJECT_MEMORY_DIR

README_MAX_LINES = 200


def _remove_readonly(func, path, _exc):
    """git 对象文件在 Windows 下是只读的，删除前先补上写权限。"""
    os.chmod(path, stat.S_IWRITE)
    func(path)


class ProjectStore:
    """项目 = 会话分类器。

    存储结构：
      DATA_DIR/projects/index.json                         项目索引（id/name/created_at/updated_at）
      AGENT_VM_DIR/project_memory/<project_id>/            项目文档库（独立 git 仓库）
        README.md                                         项目记忆索引页（≤ 200 行）
        notes/                                            计划、Spec、设计、笔记等文本
        assets/                                           图片、附件等二进制资源（gitignore）
    会话的归属写在会话自身的 meta.json 与全局 index.json 的 project_id 字段（缺省 = 未分类）。
    项目内新建会话时，系统提示只注入文档库位置与 git 交接约定。
    """

    _index_lock = threading.RLock()

    @staticmethod
    def _generate_id():
        return f"project_{uuid.uuid4().hex[:8]}"

    @classmethod
    def _valid_id(cls, project_id):
        pid = str(project_id or "")
        return pid.startswith("project_") and not any(
            c in pid for c in ("/", "\\", "..")
        )

    @classmethod
    def repo_dir(cls, project_id):
        """项目文档库的宿主机绝对路径（同时是 git 仓库根目录）。"""
        return os.path.join(PROJECT_MEMORY_DIR, project_id)

    @classmethod
    def _load_index(cls):
        with cls._index_lock:
            if os.path.exists(PROJECT_INDEX_PATH):
                try:
                    with open(PROJECT_INDEX_PATH, "r", encoding="utf-8") as f:
                        data = json.load(f) or {}
                    projects = data.get("projects") if isinstance(data, dict) else {}
                    return projects if isinstance(projects, dict) else {}
                except Exception as e:
                    print(f"[Warn][Project] Failed to read project index: {e}")
            return {}

    @classmethod
    def _save_index(cls, projects):
        with cls._index_lock:
            try:
                write_json_atomic(PROJECT_INDEX_PATH, {"projects": projects})
            except Exception as e:
                print(f"[Warn][Project] Failed to save project index: {e}")

    @classmethod
    def list_projects(cls):
        """按创建时间升序返回全部项目（老项目在上，列表顺序稳定）。"""
        projects = cls._load_index()
        items = [dict(v, id=k) for k, v in projects.items() if isinstance(v, dict)]
        items.sort(
            key=lambda p: (str(p.get("created_at") or ""), str(p.get("id") or ""))
        )
        return items

    @classmethod
    def get_project(cls, project_id):
        if not cls._valid_id(project_id):
            return None
        item = cls._load_index().get(project_id)
        return dict(item, id=project_id) if isinstance(item, dict) else None

    @classmethod
    def _init_repo(cls, folder, name):
        """写入 README 并初始化 git 仓库，提交一次初始版本供后续 git log/diff 追溯。"""
        os.makedirs(os.path.join(folder, "notes"), exist_ok=True)
        os.makedirs(os.path.join(folder, "assets"), exist_ok=True)
        with open(
            os.path.join(folder, ".gitignore"), "w", encoding="utf-8", newline="\n"
        ) as f:
            f.write("assets/\n")
        readme = (
            f"# {name} · 项目记忆\n\n"
            "> 本文件是项目记忆的索引页，不是详细文档。文字内容放到 `notes/`，"
            "图片与附件放到 `assets/`（已 gitignore，不提交），这里只保留摘要与链接。\n"
            ">\n"
            f"> 硬性限制：本文件不得超过 {README_MAX_LINES} 行。超过时把详细内容拆到"
            " `notes/<主题>/`，并在“文档索引”中登记。\n\n"
            "## 当前进度\n\n"
            "- （待补充）\n\n"
            "## 当前状态\n\n"
            "- （待补充）\n\n"
            "## 踩过的坑\n\n"
            "- （待补充）\n\n"
            "## 经验\n\n"
            "- （待补充）\n\n"
            "## 文档索引\n\n"
            "| 文档 | 内容 |\n"
            "| --- | --- |\n"
            "| `notes/` | 计划、Spec、设计、笔记等文本 |\n"
            "| `assets/` | 图片、附件等二进制资源（不提交 git） |\n\n"
            "## 交接约定\n\n"
            "- 开始工作前：`git log` / `git diff`，再读本文件确认进度与状态。\n"
            "- 任务结束后：更新本索引与相关文档，然后 `git add` / `git commit`。\n"
        )
        readme_path = os.path.join(folder, "README.md")
        with open(readme_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(readme)

        git = shutil.which("git")
        if not git:
            print(
                "[Warn][Project] git not found; created project docs dir without git repo"
            )
            return
        try:
            subprocess.run(
                [git, "init"],
                cwd=folder,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [git, "add", "-A"],
                cwd=folder,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    git,
                    "-c",
                    "user.name=PurrCat",
                    "-c",
                    "user.email=purrcat@local",
                    "commit",
                    "--no-gpg-sign",
                    "-m",
                    "chore: init project memory",
                ],
                cwd=folder,
                check=True,
                capture_output=True,
                text=True,
            )
        except Exception as e:
            print(f"[Warn][Project] Failed to init project docs git repo: {e}")

    @classmethod
    def create_project(cls, name):
        name = str(name or "").strip()
        if not name:
            raise ValueError("项目名称不能为空")
        project_id = cls._generate_id()
        folder = cls.repo_dir(project_id)
        os.makedirs(folder, exist_ok=True)
        cls._init_repo(folder, name)
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        projects = cls._load_index()
        projects[project_id] = {
            "name": name,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        cls._save_index(projects)
        return dict(projects[project_id], id=project_id)

    @classmethod
    def update_project(cls, project_id, name=None):
        projects = cls._load_index()
        item = projects.get(project_id)
        if not isinstance(item, dict):
            return None
        if name is not None:
            name = str(name).strip()
            if not name:
                raise ValueError("项目名称不能为空")
            item["name"] = name
        item["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        cls._save_index(projects)
        return dict(item, id=project_id)

    @classmethod
    def _readme_warning(cls, folder):
        """README 超过行数上限时返回提示，避免索引页无限膨胀。"""
        readme = os.path.join(folder, "README.md")
        try:
            with open(readme, "r", encoding="utf-8") as f:
                lines = sum(1 for _ in f)
        except OSError:
            return ""
        if lines > README_MAX_LINES:
            return (
                f"\n\n注意：当前 README.md 已有 {lines} 行，超过 {README_MAX_LINES} 行上限。"
                "请先把详细内容拆到 docs/ 或 notes/ 的子文件夹，"
                "再把 README 精简为索引并更新文档索引。"
            )
        return ""

    @classmethod
    def prompt_block(cls, project_id):
        """项目内新建会话时追加进系统提示的片段：文档库位置与记忆维护规范。"""
        info = cls.get_project(project_id)
        if not info:
            return ""
        name = info.get("name") or project_id
        path = cls.repo_dir(project_id)
        # 兼容升级前创建的老项目：首次使用时补建文档库
        if not os.path.isdir(path):
            cls._init_repo(path, name)
        warning = cls._readme_warning(path)
        return (
            f"# 项目记忆库：{name}\n\n"
            f"本会话属于项目「{name}」，项目记忆库（独立 git 仓库）位于：{path}\n\n"
            "README.md 是索引页，固定包含：当前进度、当前状态、踩过的坑、经验、文档索引。"
            f"README.md 不得超过 {README_MAX_LINES} 行；文字内容放到 notes/，"
            "按主题建立子文件夹，并在 README 的文档索引中登记；"
            "图片与附件放到 assets/，该目录已 gitignore，不提交。\n\n"
            "工作约定：\n"
            "1. 开始工作前，先在该目录执行 git log 与 git diff，再读 README.md，"
            "确认项目当前进度与状态。\n"
            "2. 任务结束后，更新 README 的当前进度、当前状态、踩过的坑与经验；"
            "需要展开的内容写入 notes/ 并更新文档索引，然后 git add / git commit。"
            f"{warning}"
        )

    @classmethod
    def delete_project(cls, project_id):
        projects = cls._load_index()
        if project_id not in projects:
            return False
        projects.pop(project_id)
        cls._save_index(projects)
        folder = cls.repo_dir(project_id)
        if os.path.isdir(folder):
            try:
                if sys.version_info >= (3, 12):
                    shutil.rmtree(folder, onexc=_remove_readonly)
                else:
                    shutil.rmtree(folder, onerror=_remove_readonly)
            except Exception as e:
                print(f"[Warn][Project] Failed to delete project docs library: {e}")
        return True
