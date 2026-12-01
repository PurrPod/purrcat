import os
import time
import threading
import mimetypes
import shutil
import subprocess
import tempfile
import traceback
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from src.utils.path import convert_sandbox_path
from src.tool.filesystem.history import (
    rewind_file_by_id,
    ack_backup,
    get_valid_backup_ids,
    purge_change_record,
    HISTORY_DIR,
    get_all_diffs,
)

router = APIRouter(prefix="/api/filesystem", tags=["UI Direct File Access"])


class UIRollbackReq(BaseModel):
    path: str = Field(description="目标文件的绝对路径")
    backup_id: str = Field(description="要恢复的备份 id")


class UIWriteReq(BaseModel):
    path: str = Field(description="目标文件的绝对路径")
    content: str = Field(description="写入的完整文件内容")


# ===== IDEPanel 文件操作（浏览器端降级用）=====
@router.get("/list")
def list_directory(path: str, include_hidden: bool = False):
    """列出目录内容，返回 { name, isDir, path }[]"""
    try:
        entries = []
        for entry in sorted(
            os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower())
        ):
            if entry.name.startswith(".") and not include_hidden:
                continue
            entries.append(
                {
                    "name": entry.name,
                    "isDir": entry.is_dir(),
                    "path": entry.path,
                }
            )
        return entries
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


_roots_cache: tuple[float, list[dict]] | None = None
_ROOTS_TTL = 30.0


def _windows_roots() -> list[dict]:
    """用 Win32 API 枚举盘符，避免对断开的网络盘逐盘 stat 造成卡顿。"""
    import ctypes

    roots = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    kinds = {
        2: "可移动磁盘",
        3: "本地磁盘",
        4: "网络驱动器",
        5: "光驱",
    }
    for i, letter in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        if not (mask >> i) & 1:
            continue
        path = f"{letter}:\\"
        label = kinds.get(ctypes.windll.kernel32.GetDriveTypeW(path), "磁盘")
        roots.append(
            {"name": f"{label} ({letter}:)", "path": f"{letter}:/", "isDir": True}
        )
    return roots


@router.get("/roots")
def list_roots():
    """列出本机磁盘/宗卷根，供文件管理器浏览整台电脑。结果缓存 30 秒。"""
    global _roots_cache
    now = time.time()
    if _roots_cache and now - _roots_cache[0] < _ROOTS_TTL:
        return _roots_cache[1]
    try:
        if os.name == "nt":
            roots = _windows_roots()
        else:
            roots = [{"name": "/", "path": "/", "isDir": True}]
            home = os.path.expanduser("~")
            if home and os.path.isdir(home) and home != "/":
                roots.append(
                    {
                        "name": os.path.basename(home) or home,
                        "path": home,
                        "isDir": True,
                    }
                )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    _roots_cache = (now, roots)
    return roots


@router.get("/read")
def read_file(path: str):
    """读取文件文本内容（/agent_vm 沙盒路径自动转换，含 agent_vm 层缺失回退）"""
    try:
        resolved = _resolve_preview_path(path)
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return {"content": content}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/stat")
def stat_file(path: str):
    """文件元信息：大小、是否目录，以及沙盒路径映射后的宿主机真实路径。

    前端据此区分文件夹与文件（不能靠扩展名猜：Dockerfile / Makefile 没有后缀）。
    """
    try:
        resolved = _resolve_preview_path(path)
        st = os.stat(resolved)
        return {
            "size": st.st_size,
            "is_dir": os.path.isdir(resolved),
            "real_path": resolved,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/write")
def write_file(req: UIWriteReq):
    """写入文件文本内容（自动创建父目录，/agent_vm 沙盒路径自动转换）"""
    try:
        resolved = convert_sandbox_path(req.path)
        os.makedirs(os.path.dirname(resolved), exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(req.content)
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def parse_history_filename(filename: str):
    """解析 <safe_path>@<backup_id> 备份文件名；非法或 .empty 返回 None。"""
    if filename.endswith(".empty"):
        return None
    parts = filename.rsplit("@", 1)
    if len(parts) != 2:
        return None
    safe_path_part, backup_id = parts
    # 还原原始路径格式并补 / 前缀使其成为沙盒路径
    sandbox_path = "/" + safe_path_part.replace("%", os.sep)
    return {
        "id": filename,
        "path": sandbox_path,
        "backup_id": backup_id,
        "time": "",
    }


def agent_vm_fallback_relative(path: str) -> str | None:
    """为漏写 agent_vm 层的路径生成 /agent_vm/<stripped>；已含该层则返回 None。"""
    norm = str(path or "").replace("\\", "/")
    if "agent_vm" in norm:
        return None
    stripped = norm
    # 去掉可能的盘符前缀 (D:/xxx -> xxx) 再拼 agent_vm
    if len(stripped) >= 2 and stripped[1] == ":":
        stripped = stripped[2:]
    stripped = stripped.lstrip("/")
    return f"/agent_vm/{stripped}"


@router.get("/history_list")
def get_history_list():
    """直接读取 .agent_history 目录，返回真实存在的备份文件列表"""
    if not os.path.exists(HISTORY_DIR):
        return []

    history_list = []
    for f in os.listdir(HISTORY_DIR):
        entry = parse_history_filename(f)
        if entry:
            history_list.append(entry)

    return history_list


@router.get("/backups")
def api_get_valid_backups():
    """提供给前端：校验哪些快照还在硬盘上存活"""
    try:
        ids = get_valid_backup_ids()
        return {"status": "success", "valid_ids": ids}
    except Exception:
        traceback.print_exc()
        return {"status": "error", "valid_ids": []}


@router.post("/undo")
def ui_undo_action(req: UIRollbackReq):
    """提供给前端 UI 的一键回滚（最高权限）"""
    try:
        resolved_path = convert_sandbox_path(req.path)
        result_msg = rewind_file_by_id(resolved_path, req.backup_id)
        return {"status": "success", "message": result_msg}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"回滚失败: {str(e)}")


@router.post("/ack")
def ui_ack_action(req: UIRollbackReq):
    """用户确认更改，删除磁盘备份，解决空间膨胀"""
    try:
        resolved_path = convert_sandbox_path(req.path)
        removed = ack_backup(resolved_path, req.backup_id)
        if removed == 0:
            # 当前沙盒解析不到任何备份：文件可能已被外部迁移或销毁
            # （沙盒迁移是换索引而非移动文件夹），直接清掉这条改动记录
            if purge_change_record(req.path) > 0:
                return {"status": "success", "purged_stale": True}
        return {"status": "success"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"清理备份失败: {str(e)}")


@router.post("/ack_all")
def ui_ack_all_action():
    """一键接受全部更改：对所有未确认变更执行 ack，清理全部备份"""
    try:
        diffs = get_all_diffs()
        failed = 0
        purged_stale = 0
        for d in diffs:
            try:
                resolved_path = convert_sandbox_path(d["path"])
                if ack_backup(resolved_path, d["newest_backup_id"]) == 0:
                    # 当前沙盒解析不到：文件已被外部迁移或销毁，直接清掉该记录
                    if purge_change_record(d["path"]) > 0:
                        purged_stale += 1
            except Exception:
                traceback.print_exc()
                failed += 1
        if failed > 0:
            return {"status": "partial", "failed": failed, "total": len(diffs)}
        return {"status": "success", "total": len(diffs), "purged_stale": purged_stale}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"批量清理备份失败: {str(e)}")


@router.get("/diffs")
def api_get_global_diffs():
    """🌟 新增：提供给前端全局读取所有未确认的代码变更 (DiffView)"""
    try:
        diffs = get_all_diffs()
        return {"status": "success", "diffs": diffs}
    except Exception as e:
        import traceback

        traceback.print_exc()
        # 🌟 修改这里：把报错的详细信息放到返回体里
        return {"status": "error", "diffs": [], "message": str(e)}


def _resolve_preview_path(path: str) -> str:
    """
    将前端传来的（可能是沙盒或相对）路径映射为真实物理绝对路径。
    含 agent_vm 沙盒层缺失时的回退查找逻辑。
    """
    resolved_path = convert_sandbox_path(path)

    # 路径回退：Agent 有时输出的路径漏掉了 agent_vm 沙盒层
    # 如果原始路径找不到，且路径不含 agent_vm，尝试在 agent_vm 下查找
    if not os.path.exists(resolved_path):
        fallback_rel = agent_vm_fallback_relative(path)
        if fallback_rel:
            fallback = convert_sandbox_path(fallback_rel)
            if os.path.exists(fallback):
                resolved_path = fallback

    return resolved_path


@router.get("/resolve")
def resolve_path(path: str):
    """
    返回沙盒/相对路径对应的宿主机真实绝对路径。
    供前端构造 file:// URL，在内置浏览器中打开本地 HTML/SVG
    （复用内置浏览器的元素 pick + 评论能力）。
    """
    try:
        resolved = _resolve_preview_path(path)
        # 文件夹同样需要映射（聊天里的目录链接要回到资源管理器打开）
        if not os.path.exists(resolved):
            raise HTTPException(status_code=404, detail=f"Path not found: {path}")
        return {"real_path": resolved}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/preview")
def preview_file(path: str):
    """
    接收绝对路径，返回文件流给前端预览。
    用于绕过浏览器对 file:// 协议的同源与安全限制。
    """
    resolved_path = _resolve_preview_path(path)

    if not os.path.exists(resolved_path) or not os.path.isfile(resolved_path):
        raise HTTPException(status_code=404, detail=f"File not found: {path}")

    mime_type, _ = mimetypes.guess_type(resolved_path)
    if not mime_type:
        mime_type = "application/octet-stream"

    return FileResponse(resolved_path, media_type=mime_type)


_DOC_EXTS = {".docx", ".xlsx", ".xls", ".pptx"}
_DOC_MAX_BYTES = 20 * 1024 * 1024
_DOC_MAX_CHARS = 2_000_000
_DOC_CACHE: dict[str, tuple[float, int, str]] = {}
_DOC_CACHE_LOCK = threading.Lock()
_DOC_CONVERT_LOCK = threading.Lock()
_MARKITDOWN = None


def _markitdown():
    global _MARKITDOWN
    if _MARKITDOWN is None:
        from markitdown import MarkItDown

        _MARKITDOWN = MarkItDown()
    return _MARKITDOWN


@router.get("/document")
def document_preview(path: str):
    """把 docx / xlsx / pptx 转成 Markdown，供文件管理插件统一渲染。"""
    resolved = _resolve_preview_path(path)
    if not os.path.isfile(resolved):
        raise HTTPException(status_code=404, detail=f"File not found: {path}")
    ext = os.path.splitext(resolved)[1].lower()
    if ext not in _DOC_EXTS:
        raise HTTPException(status_code=415, detail=f"Unsupported document: {ext}")

    size = os.path.getsize(resolved)
    if size > _DOC_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Document too large (20 MB limit)")
    mtime = os.path.getmtime(resolved)

    with _DOC_CACHE_LOCK:
        cached = _DOC_CACHE.get(resolved)
        if cached and cached[0] == mtime and cached[1] == size:
            return {"kind": "markdown", "content": cached[2]}

    try:
        with _DOC_CONVERT_LOCK:
            result = _markitdown().convert(resolved)
        content = str(result.text_content or "")
        if len(content) > _DOC_MAX_CHARS:
            content = content[:_DOC_MAX_CHARS] + "\n\n…"
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"文档解析失败：{e}")

    with _DOC_CACHE_LOCK:
        if len(_DOC_CACHE) >= 24:
            _DOC_CACHE.pop(next(iter(_DOC_CACHE)))
        _DOC_CACHE[resolved] = (mtime, size, content)
    return {"kind": "markdown", "content": content}


# ---- 本地 Office 引擎：优先 LibreOffice，其次 Windows 已安装的 Office（COM）----
# 引擎都来自用户本机，不随安装包分发；都没有时前端回退到上面的 Markdown 渲染。
_OFFICE_EXTS = {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}
_OFFICE_MAX_BYTES = 50 * 1024 * 1024
_OFFICE_CACHE_DIR = os.path.join(tempfile.gettempdir(), "purrcat_office_pdf")
_OFFICE_ENGINE: tuple[str, str] | None | bool = (
    False  # False=未探测；None=无引擎；('libreoffice', exe) / ('com', '')
)
_OFFICE_ENGINE_LOCK = threading.Lock()
_OFFICE_CONVERT_LOCK = threading.Lock()


def _find_office_engine() -> tuple[str, str] | None:
    """返回可用引擎：('libreoffice', soffice 路径) 或 ('com', '')；结果缓存。"""
    global _OFFICE_ENGINE
    with _OFFICE_ENGINE_LOCK:
        if _OFFICE_ENGINE is not False:
            return _OFFICE_ENGINE  # type: ignore[return-value]
        candidates = [
            shutil.which("soffice"),
            shutil.which("libreoffice"),
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
            "/Applications/LibreOffice.app/Contents/MacOS/soffice",
            "/usr/bin/soffice",
        ]
        found = next((c for c in candidates if c and os.path.isfile(c)), None)
        if found:
            _OFFICE_ENGINE = ("libreoffice", found)
        elif os.name == "nt":
            try:
                import win32com.client  # noqa: F401

                _OFFICE_ENGINE = ("com", "")
            except Exception:
                _OFFICE_ENGINE = None
        else:
            _OFFICE_ENGINE = None
        return _OFFICE_ENGINE


def _convert_with_com(src: str, out_pdf: str) -> bool:
    """用本机 Word / Excel / PowerPoint 导出 PDF（保真度最高，首次启动较慢）。"""
    ext = os.path.splitext(src)[1].lower()
    try:
        import pythoncom
        import win32com.client as win32
    except Exception:
        return False
    pythoncom.CoInitialize()
    app = None
    doc = None
    try:
        if ext in (".doc", ".docx"):
            app = win32.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            doc = app.Documents.Open(src, ReadOnly=True, AddToRecentFiles=False)
            doc.SaveAs(out_pdf, FileFormat=17)
        elif ext in (".xls", ".xlsx"):
            app = win32.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            doc = app.Workbooks.Open(src, ReadOnly=True)
            doc.ExportAsFixedFormat(0, out_pdf)
        elif ext in (".ppt", ".pptx"):
            app = win32.DispatchEx("PowerPoint.Application")
            doc = app.Presentations.Open(src, ReadOnly=True, WithWindow=False)
            doc.SaveAs(out_pdf, 32)
        else:
            return False
        return os.path.isfile(out_pdf)
    except Exception:
        return False
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception:
            pass
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def _office_pdf_path(resolved: str) -> str | None:
    """把 Office 文档转换为 PDF 并缓存；无引擎或失败时返回 None。"""
    engine = _find_office_engine()
    if not engine:
        return None
    mtime = os.path.getmtime(resolved)
    size = os.path.getsize(resolved)
    stem = os.path.splitext(os.path.basename(resolved))[0]
    # 缓存键带上路径哈希，避免同名文件互相覆盖
    key = f"{abs(hash(resolved)):x}_{int(mtime)}_{size}"
    out_dir = os.path.join(_OFFICE_CACHE_DIR, key)
    out_pdf = os.path.join(out_dir, stem + ".pdf")
    if os.path.isfile(out_pdf):
        return out_pdf
    os.makedirs(out_dir, exist_ok=True)
    with _OFFICE_CONVERT_LOCK:
        if os.path.isfile(out_pdf):
            return out_pdf
        if engine[0] == "libreoffice":
            try:
                subprocess.run(
                    [
                        engine[1],
                        "--headless",
                        "--norestore",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        out_dir,
                        resolved,
                    ],
                    capture_output=True,
                    timeout=90,
                    check=False,
                )
            except Exception:
                return None
        else:
            _convert_with_com(resolved, out_pdf)
    return out_pdf if os.path.isfile(out_pdf) else None


@router.get("/office-pdf")
def office_pdf(path: str):
    """用本地 LibreOffice 把 Office 文档转成 PDF（保真度接近原生应用）。

    未安装引擎时返回 501，前端据此回退到 Markdown 预览。
    """
    resolved = _resolve_preview_path(path)
    if not os.path.isfile(resolved):
        raise HTTPException(status_code=404, detail=f"File not found: {path}")
    ext = os.path.splitext(resolved)[1].lower()
    if ext not in _OFFICE_EXTS:
        raise HTTPException(status_code=415, detail=f"Unsupported document: {ext}")
    if os.path.getsize(resolved) > _OFFICE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Document too large (50 MB limit)")
    pdf = _office_pdf_path(resolved)
    if not pdf:
        raise HTTPException(status_code=501, detail="未检测到本地 LibreOffice")
    return FileResponse(pdf, media_type="application/pdf")
