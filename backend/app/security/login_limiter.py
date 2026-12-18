"""后台登录失败限流：同一来源 IP 5 分钟内失败 10 次后拒绝到窗口结束。

状态放在进程内存里，依赖「后端只跑单实例」这个前提。
"""

from collections import defaultdict, deque

from fastapi import Request

from app.errors import AppError

LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 300
LOGIN_LIMITED_MESSAGE = "登录尝试次数过多，请 5 分钟后再试"

_failures: dict[str, deque[float]] = defaultdict(deque)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "-"


def check_login_allowed(ip: str, now: float) -> None:
    queue = _failures.get(ip)
    if queue:
        _prune(queue, now)
        if len(queue) >= LOGIN_MAX_FAILURES:
            raise AppError(LOGIN_LIMITED_MESSAGE, 42900, 429)


def record_login_failure(ip: str, now: float) -> None:
    queue = _failures[ip]
    _prune(queue, now)
    queue.append(now)


def reset_login_failures(ip: str) -> None:
    _failures.pop(ip, None)


def reset_login_limiter() -> None:
    _failures.clear()


def _prune(queue: deque[float], now: float) -> None:
    while queue and queue[0] <= now - LOGIN_WINDOW_SECONDS:
        queue.popleft()
