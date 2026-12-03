"""
PurrCat 首次启动自动初始化模块
检查 ~/.purrcat 是否存在，不存在则生成默认配置文件。

默认模板与配置字典在 initial_templates；本模块只负责落盘与幂等判断。
"""

import os
import shutil

from src.utils import initial_templates
from src.utils._fs import write_json, write_text
from src.utils.config import (
    PURRCAT_DIR,
    AGENT_CORE_DIR,
    MODEL_CONFIG_PATH,
    SENSOR_CONFIG_PATH,
    FILE_CONFIG_PATH,
    MCP_CONFIG_PATH,
    SOUL_MD_PATH,
    BASE_DIR,
    ACP_RELAY_PATH,
    GRAPHS_DIR,
    SKILL_DIR,
    get_acp_token,
)
from src.utils.initial_templates import (
    DEFAULT_PARADIGM_YAML,
    SOUL_MD_TEMPLATE,
)

__all__ = [
    "DEFAULT_PARADIGM_YAML",
    "deploy_acp_relay",
    "ensure_initialized",
    "sync_builtin_skills",
]

# 仓库内置技能源目录（开发态=仓库；打包后=_internal/src/utils/builtin_skills）
BUILTIN_SKILLS_DIR = os.path.join(BASE_DIR, "src", "utils", "builtin_skills")


def sync_builtin_skills() -> list[str]:
    """把仓库内置技能补到 ~/.purrcat/skills。

    - 只补缺失的技能目录，已存在的目录保留用户修改，不覆盖
    - 返回本次同步的技能名，便于启动日志与测试断言
    """
    if not os.path.isdir(BUILTIN_SKILLS_DIR):
        return []
    os.makedirs(SKILL_DIR, exist_ok=True)
    synced = []
    for name in sorted(os.listdir(BUILTIN_SKILLS_DIR)):
        src = os.path.join(BUILTIN_SKILLS_DIR, name)
        dst = os.path.join(SKILL_DIR, name)
        if not os.path.isdir(src) or os.path.exists(dst):
            continue
        shutil.copytree(src, dst)
        synced.append(name)
    for name in synced:
        print(f"[Info][Init] Builtin skill synced: {name}")
    return synced


# ==========================================
# 文件生成
# ==========================================


def _generate_all_configs():
    """在 ~/.purrcat 下生成缺失的默认配置文件（幂等：逐文件检查，已有文件绝不覆盖）"""
    os.makedirs(PURRCAT_DIR, exist_ok=True)
    os.makedirs(AGENT_CORE_DIR, exist_ok=True)

    # JSON 配置文件
    if not os.path.exists(MODEL_CONFIG_PATH):
        write_json(MODEL_CONFIG_PATH, initial_templates.model_config_dict())
    if not os.path.exists(SENSOR_CONFIG_PATH):
        write_json(SENSOR_CONFIG_PATH, initial_templates.sensor_config_dict())
    if not os.path.exists(FILE_CONFIG_PATH):
        write_json(FILE_CONFIG_PATH, initial_templates.file_config_dict())
    if not os.path.exists(MCP_CONFIG_PATH):
        write_json(MCP_CONFIG_PATH, initial_templates.mcp_config_dict())

    # ACP 网关 token 预生成（幂等）：启动即落盘，编辑器 relay 冷启动即可读到，
    # 修掉"首个 /acp/rpc 请求才生成"导致的 relay 永久退出问题
    try:
        get_acp_token()
    except Exception as e:
        print(f"[Warn][Init] Failed to pre-generate ACP token: {e}")

    # ACP 转接脚本部署/刷新（幂等）：~/.purrcat/bin/acp_relay.py
    deploy_acp_relay()

    # core/ 目录文件
    if not os.path.exists(SOUL_MD_PATH):
        write_text(SOUL_MD_PATH, SOUL_MD_TEMPLATE)

    sync_builtin_skills()

    print(f"[Info][Init] Config directory ready: {PURRCAT_DIR}")


# ==========================================
# ACP 转接脚本部署
# ==========================================


def deploy_acp_relay(force: bool = False) -> bool:
    """把 ACP 转接脚本部署到 ~/.purrcat/bin/acp_relay.py。

    - 源：BASE_DIR/scripts/acp_relay.py（开发态=仓库；打包后=_internal/scripts）
    - 幂等：已部署且内容与内置源一致时跳过；force=True 或内容有变（升级）时覆盖
    - 编辑器配置指向该稳定路径，App 升级后自动刷新，用户侧配置永不失效
    """
    src = os.path.join(BASE_DIR, "scripts", "acp_relay.py")
    if not os.path.isfile(src):
        print(f"[Warn][Init] ACP relay source missing: {src}")
        return False
    try:
        with open(src, "r", encoding="utf-8") as f:
            source = f.read()
        if not force and os.path.isfile(ACP_RELAY_PATH):
            with open(ACP_RELAY_PATH, "r", encoding="utf-8") as f:
                if f.read() == source:
                    return True  # 已是最新，无需动
        write_text(ACP_RELAY_PATH, source)
        print(f"[Info][Init] ACP relay deployed: {ACP_RELAY_PATH}")
        return True
    except Exception as e:
        print(f"[Error][Init] ACP relay deployment failed: {e}")
        return False


# ==========================================
# 对外入口
# ==========================================


def ensure_initialized():
    """确保 ~/.purrcat 及全部默认配置就绪（幂等：逐文件补缺，绝不覆盖用户已有配置）

    注意：必须在所有业务模块 import 之前调用。import 链上存在模块级副作用
    （如 usage_tracer 实例化时会创建 ~/.purrcat 子目录），若目录先被创建，
    这里不能再以"目录是否存在"作为跳过依据，否则模板永远不会生成。
    """
    first_run = not os.path.exists(PURRCAT_DIR)
    if first_run:
        print("[Info][Init] First run; initializing ~/.purrcat ...")
    _generate_all_configs()

    # 🌟 文件级版本/结构检测：缺失补模板、旧版删废弃字段并迁移、损坏文件备份后重建；
    # 全部自动执行，改写前备份到 ~/.purrcat/backups/config-<ts>/
    try:
        from src.utils.config_migration import migrate_configs

        report = migrate_configs()
        if report["changed"]:
            print(
                f"[Info][Init] Migrated config structure: {report['changed']} item(s)"
                + (f" (backup: {report['backup_dir']})" if report["backup_dir"] else "")
            )
        for item in report["files"]:
            if item.get("error"):
                print(
                    f"[Warn][Init] Config migration failed {item['path']}: {item['error']}"
                )
    except Exception as e:
        print(f"[Warn][Init] Config structure check failed: {e}")

    # 内置图（skill_eval）落盘到用户图目录，缺失或被改动时用模板修复
    from src.harness.graph_init import ensure_builtin_graphs

    ensure_builtin_graphs(GRAPHS_DIR)

    # 默认范式由系统维护：与随包模板不一致时直接覆盖
    from src.utils.paradigm_api import (
        ensure_builtin_worker_paradigm,
        ensure_default_paradigm,
    )

    ensure_default_paradigm()
    ensure_builtin_worker_paradigm()

    if first_run:
        print(
            f"[Info][Init] Edit {MODEL_CONFIG_PATH} to set your Agent model and API key"
        )
        print("")
