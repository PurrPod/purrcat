"""sensor 沙盒脚手架模板（骨架 / 配置 / 网关夹具）。"""

import json


def build_sensor_skeleton(sensor_name: str) -> str:
    """全新 sensor 的可运行骨架（ACP 方言）：握手 → 凭证校验 → 事件线程 → update 消费循环"""
    return f'''# /// script
# requires-python = ">=3.10"
# dependencies = [
#     # 在此声明依赖，如 "lark-oapi"
# ]
# ///

import sys
import json
import os
import threading
import time

# 🌟 铁律：stdout 是协议通道，print 日志必须全部转到 stderr
_REAL_STDOUT = sys.stdout
sys.stdout = sys.stderr

SENSOR_NAME = "{sensor_name}"
_SESSION_NEW_ID = 2

_REQ_ID = 2  # 1/2 留给握手
_REQ_LOCK = threading.Lock()
_PENDING = {{}}  # rid -> {{"event", "result"}}（仅 track=True 的请求可等响应）
_SID = ""
_SID_READY = threading.Event()
_REPORTED = set()  # 已上报过的失败详情（同一失败只报一次，避免重连风暴刷屏）


def send_request(method: str, params: dict, track: bool = False, rid=None) -> int:
    global _REQ_ID
    with _REQ_LOCK:
        if rid is None:
            _REQ_ID += 1
            rid = _REQ_ID
        if track:
            _PENDING[rid] = {{"event": threading.Event(), "result": None}}
    _REAL_STDOUT.write(
        json.dumps(
            {{"jsonrpc": "2.0", "id": rid, "method": method, "params": params}},
            ensure_ascii=False,
        )
        + "\\n"
    )
    _REAL_STDOUT.flush()
    return rid


def wait_response(rid: int, timeout: float = 30.0):
    """等你发出的某个请求的响应（仅 track=True 的请求可等）"""
    h = _PENDING.get(rid)
    if not h:
        return None
    h["event"].wait(timeout)
    with _REQ_LOCK:
        return _PENDING.pop(rid, {{}}).get("result")


def acp_connect() -> None:
    """握手：initialize + session/new（宿主 stdio 桥会强制改写为 follow_active，
    使后续 prompt 直达当前活跃会话；此保证来自桥，不是网关默认值）"""
    send_request("initialize", {{"clientInfo": {{"name": SENSOR_NAME}}}}, rid=1)
    send_request(
        "session/new", {{"clientInfo": {{"name": SENSOR_NAME}}}}, rid=_SESSION_NEW_ID
    )


def prompt_agent(text: str) -> None:
    """把消息注入当前活跃会话。

    🌟 必须先等 session/new 的响应拿到 sessionId 再发——带着空 sessionId 发出去的
    prompt 会被网关静默丢弃，表现为"消息没人收到"。

    🌟 只用来上报**失败详情**。连接成功请保持静默，严禁推送"连接成功"之类的调试信息。
    """
    _SID_READY.wait(timeout=30)
    if not _SID:
        print(f"❌ [{{SENSOR_NAME}}] 未拿到 sessionId，本次注入被跳过")
        return
    send_request(
        "session/prompt",
        {{"sessionId": _SID, "prompt": [{{"type": "text", "text": text}}]}},
    )


def report_failure(detail: str) -> None:
    """上报失败详情（同一条只报一次，避免重连风暴刷屏）；成功时严禁上报"""
    key = detail[:120]
    if key in _REPORTED:
        return
    _REPORTED.add(key)
    prompt_agent(f"[{{SENSOR_NAME}} 异常] {{detail}}")


def handle_notification(msg: dict) -> None:
    """处理网关下发：session/update（Agent 回复）与 _purrcat/file（文件）"""
    method = msg.get("method", "")
    params = msg.get("params", {{}})

    if method == "session/update":
        update = params.get("update", {{}})
        kind = update.get("sessionUpdate", "")
        if kind in ("agent_message", "agent_message_chunk"):
            text = update.get("content", {{}}).get("text", "")
            print(f"💬 [{{SENSOR_NAME}}] 收到 Agent 回复: {{text}}")
            # TODO: 把 text 转发到外部渠道（注意在后台线程执行网络请求）
    elif method == "_purrcat/file":
        import base64

        name = params.get("name", "file")
        data = base64.b64decode(params.get("content_b64", ""))
        print(f"📎 [{{SENSOR_NAME}}] 收到网关文件: {{name}} ({{len(data)}} bytes)")
        # TODO: 解码后发送到外部渠道（注意在后台线程执行网络请求）


def check_auth() -> bool:
    """启动凭证检查：缺凭证时**上报失败详情**并保持存活（不发布鉴权教程、不静默退出）"""
    # TODO: 按实际情况替换凭证名
    missing = [k for k in ("MY_TOKEN",) if not os.environ.get(k, "")]
    if missing:
        print(f"❌ [{{SENSOR_NAME}}] 缺少必需凭证：{{', '.join(missing)}}")
        report_failure(
            "缺少必需凭证：" + ", ".join(missing) + "，请补齐后重新加载本 sensor。"
        )
        return False
    return True


def start_event_listener():
    """后台线程：连接外部服务，把事件 prompt 给 Agent。此处为占位示例。"""

    def _worker():
        while True:
            try:
                # TODO: 替换为真实外部服务连接/监听逻辑
                # 🌟 连上成功后保持静默，不要 prompt_agent 推送成功调试信息
                time.sleep(3600)
            except Exception as e:
                print(f"❌ [{{SENSOR_NAME}}] 事件监听崩溃，5秒后重试: {{e}}")
                # 只有失败才上报；report_failure 自带去重，重连风暴不会刷屏
                report_failure(f"外部服务连接失败，5秒后重试：{{e}}")
                time.sleep(5)

    threading.Thread(target=_worker, daemon=True).start()


def bootstrap() -> None:
    """等握手完成（拿到 sessionId）后再鉴权与起监听，避免注入被静默丢弃"""
    if not _SID_READY.wait(timeout=30):
        print(f"⚠️ [{{SENSOR_NAME}}] 等待会话绑定超时，保持存活待命")
    if not check_auth():
        # 凭证未就绪：仍保持进程存活，热重启读到新 env 后自动恢复
        pass
    start_event_listener()


def stdin_loop() -> None:
    """主线程：消费网关下发（session/new 响应用于回填 sessionId）"""
    global _SID
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(msg, dict):
            continue  # 合法 JSON 但不是对象（如 []、123），一律忽略，绝不崩主循环
        if "method" in msg:
            try:
                handle_notification(msg)
            except Exception as e:
                print(f"❌ [{{SENSOR_NAME}}] 处理下发消息异常: {{e}}")
            continue
        if msg.get("id") == _SESSION_NEW_ID and "result" in msg:
            _SID = (msg.get("result") or {{}}).get("sessionId", "")
            _SID_READY.set()
            continue
        rid = msg.get("id")
        with _REQ_LOCK:
            h = _PENDING.get(rid)
        if h is not None:
            h["result"] = msg.get("result") if "result" in msg else msg.get("error")
            h["event"].set()


acp_connect()
threading.Thread(target=bootstrap, daemon=True).start()
stdin_loop()
'''


def build_sensor_config_template(sensor_name: str) -> str:
    return json.dumps(
        {
            "name": sensor_name,
            "env": {"MY_TOKEN": ""},
            "tool_detail": False,
            "source": "remote",
        },
        indent=2,
        ensure_ascii=False,
    )


def build_sensor_gateway_probe() -> str:
    """沙盒自测夹具：宿主同款真网关的精简版，供 Agent 免提交快速自检协议面"""
    return '''#!/usr/bin/env python3
"""Sensor 沙盒自测夹具（真网关精简版）

用法（在沙盒根目录执行）:
    uv run evals/gateway_probe.py

它扮演网关拉起插件包目录（<name>/）里的 sensor，验证：握手顺序 / 缺凭证失败上报 / sessionId 回填 /
stdout 纯净 / 空转存活。宿主侧的正式体检（含 L0 静态契约）由 KernelUpgrade(action="test", type="sensor") 触发。
"""

import json
import os
import subprocess
import sys
import threading
import time

SID = "SID_SELFTEST"
WORKPLACE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STDERR_LOG = os.path.join(WORKPLACE, "evals", "probe_stderr.log")


def _resolve_plugin_dir():
    """定位插件包目录：workplace 下含 <name>/<name>.py 与 sensor_config.json 的子目录。"""
    for item in sorted(os.listdir(WORKPLACE)):
        candidate = os.path.join(WORKPLACE, item)
        if os.path.isdir(candidate) and os.path.isfile(
            os.path.join(candidate, "%s.py" % item)
        ):
            return candidate
    return WORKPLACE


ROOT = _resolve_plugin_dir()


def find_sensor():
    """优先用 sensor_config.json 的 name 定位本体，否则退化为根目录第一个 .py"""
    cfg_path = os.path.join(ROOT, "sensor_config.json")
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                name = json.load(f).get("name")
            if name:
                path = os.path.join(ROOT, "%s.py" % name)
                if os.path.isfile(path):
                    return name, path
        except Exception:
            pass
    for item in sorted(os.listdir(ROOT)):
        if item.endswith(".py") and not item.startswith("_"):
            path = os.path.join(ROOT, item)
            if os.path.isfile(path):
                return item, path
    return None, None


def declared_env(sensor_name):
    cfg_path = os.path.join(ROOT, "sensor_config.json")
    if not os.path.exists(cfg_path):
        return []
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            env = json.load(f).get("env", {})
        return sorted(env.keys()) if isinstance(env, dict) else []
    except Exception:
        return []


def main():
    sensor_name, script = find_sensor()
    if not script:
        print("\\u274c 未在沙盒根目录找到 sensor 脚本")
        return 1

    env = dict(os.environ)
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    for key in declared_env(sensor_name):
        env[key] = ""

    stderr_f = open(STDERR_LOG, "w", encoding="utf-8", errors="replace")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(
        ["uv", "run", script],
        cwd=ROOT,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr_f,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=flags,
    )

    requests, prompts, polluted = [], [], []
    started = time.time()

    def pump():
        for line in proc.stdout:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                msg = json.loads(stripped)
            except json.JSONDecodeError:
                polluted.append(stripped)
                continue
            if not isinstance(msg, dict):
                polluted.append(stripped)
                continue
            if "method" in msg:
                if msg.get("method") == "session/prompt":
                    prompts.append(msg)
                req_id = msg.get("id")
                if req_id == 2 and msg.get("method") == "session/new":
                    reply = {"jsonrpc": "2.0", "id": 2, "result": {"sessionId": SID}}
                elif req_id is not None:
                    reply = {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32000, "message": "probe"},
                    }
                else:
                    continue
                try:
                    proc.stdin.write(json.dumps(reply) + "\\n")
                    proc.stdin.flush()
                except Exception:
                    pass
                requests.append(msg)
            elif "id" in msg:
                requests.append(msg)

    threading.Thread(target=pump, daemon=True).start()

    def wait(pred, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline and proc.poll() is None:
            if pred():
                return True
            time.sleep(0.2)
        return pred()

    got_handshake = wait(
        lambda: any(r.get("id") == 1 for r in requests)
        and any(r.get("id") == 2 for r in requests),
        120,
    )
    got_prompt = wait(lambda: bool(prompts), 90)
    time.sleep(3)
    alive = proc.poll() is None

    order = [r.get("id") for r in requests if r.get("id") in (1, 2)]
    seen, ordered = set(), []
    for i in order:
        if i not in seen:
            seen.add(i)
            ordered.append(i)

    sid = prompts[0].get("params", {}).get("sessionId") if prompts else None
    text = ""
    if prompts:
        for block in prompts[0].get("params", {}).get("prompt", []) or []:
            if isinstance(block, dict) and block.get("type") == "text":
                text += block.get("text", "")

    checks = [
        ("uv 拉起并完成握手", got_handshake, "检查 PEP 723 依赖与启动异常"),
        ("握手顺序 1 \\u2192 2", ordered[:2] == [1, 2], "必须先 initialize 再 session/new"),
        ("空凭证上报失败详情", got_prompt, "缺凭证必须用 session/prompt 上报失败详情，不能静默哑掉"),
        ("sessionId 回填", sid == SID, "应为网关回填的 %s，当前 %r" % (SID, sid)),
        ("stdout 纯净", not polluted, "非协议输出: %r" % (polluted[:2],)),
        ("空转不退出", alive, "进程自行退出（详见 evals/probe_stderr.log）"),
    ]

    print("=" * 56)
    print("Sensor 自测夹具（真网关精简版）: %s" % sensor_name)
    print("=" * 56)
    failed = 0
    for title, ok, hint in checks:
        if ok:
            print("  \\u2705 %s" % title)
        else:
            failed += 1
            print("  \\u274c %s \\u2014 %s" % (title, hint))

    if text:
        print("\\n\\u2139\\ufe0f 抓到的上报文本:\\n%s" % text[:400])

    if proc.poll() is None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                )
            else:
                proc.terminate()
        except Exception:
            pass
    stderr_f.close()

    print(
        "\\n%s  用时 %.1fs，stderr 日志: evals/probe_stderr.log"
        % ("\\u2705 自测通过" if failed == 0 else "\\u274c %d 项未通过" % failed,
           time.time() - started)
    )
    print("提示：宿主正式体验证请用 KernelUpgrade(action='test', type='sensor')，它还会跑 L0 静态契约。")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
'''
