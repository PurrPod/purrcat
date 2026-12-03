import time
import traceback

from src.model.core.retry import (
    MAX_RETRIES,
    backoff_seconds,
    is_retryable_error,
    strip_model_prefix,
)


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}")


class LLMClient:
    """纯粹的执行器，负责 OpenAI Client 的实例化与重试策略"""

    def __init__(self, api_key: str, base_url: str):
        # openai 首次导入约 1.5s（1000+ 个类型模块），只在真正建客户端时承担
        from openai import OpenAI

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=60.0,  # 强制设定 30 秒超时，避免无限期挂起
        )

    def execute_chat(
        self,
        model_name: str,
        messages: list,
        task_id: str,
        semaphore,
        tools: list = None,
        cancel_event=None,
        **kwargs,
    ):
        """执行同步阻塞请求，处理限速和退避；cancel_event 置位时立即中止重试"""
        from openai import APIError, RateLimitError

        model_name = strip_model_prefix(model_name)
        request_params = {"model": model_name, "messages": messages}
        if tools:
            request_params["tools"] = tools
        request_params.update(kwargs)

        for attempt in range(MAX_RETRIES):
            if cancel_event is not None and cancel_event.is_set():
                log(f"[Warn][Model] Task {task_id} cancelled by user; stopping retries")
                raise InterruptedError(f"cancelled: task {task_id} interrupted by user")
            try:
                with semaphore:
                    time.sleep(0.2)
                    return self.client.chat.completions.create(**request_params)
            except (RateLimitError, APIError) as e:
                if is_retryable_error(e):
                    if attempt == MAX_RETRIES - 1:
                        log(
                            f"[Error][Model] Task {task_id} hit max retries after rate limit/network errors"
                        )
                        raise Exception(f"RetryLimitExceeded: {e}")
                    sleep_time = backoff_seconds(attempt)
                    log(
                        f"[Warn][Model] Task {task_id} temporary error ({type(e).__name__}); "
                        f"retrying in {sleep_time:.1f}s..."
                    )
                    # 可打断退避：等待期间收到用户打断信号立即放弃重试
                    if cancel_event is not None:
                        if cancel_event.wait(sleep_time):
                            log(
                                f"[Warn][Model] Task {task_id} cancelled during backoff"
                            )
                            raise InterruptedError(
                                f"cancelled: task {task_id} interrupted by user"
                            )
                    else:
                        time.sleep(sleep_time)
                else:
                    # 对于明确的参数错误 (400) 或权限错误 (401/403)，不应重试，直接抛出
                    log(
                        f"[Error][Model] Unrecoverable API error:\n{traceback.format_exc()}"
                    )
                    raise e
            except Exception as e:
                log(
                    f"[Error][Model] System or network error:\n{traceback.format_exc()}"
                )
                raise e
