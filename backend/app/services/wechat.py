"""微信小程序接口封装。

jscode2session 走微信官方接口；测试中通过 `set_code2session_override` 注入假实现。
"""

import logging
import urllib.parse
import urllib.request

from app.config import get_settings
from app.errors import Unauthorized

logger = logging.getLogger("rowing.wechat")

_jscode2session_override = None

CODE2SESSION_URL = "https://api.weixin.qq.com/sns/jscode2session"


def set_code2session_override(func) -> None:
    """测试注入用。"""
    global _jscode2session_override
    _jscode2session_override = func


def reset_code2session_override() -> None:
    global _jscode2session_override
    _jscode2session_override = None


def code2session(code: str) -> dict:
    """用登录凭证换取 openid 与 session_key。"""
    if _jscode2session_override is not None:
        return _jscode2session_override(code)

    settings = get_settings()
    if not settings.wechat_app_id or not settings.wechat_app_secret:
        raise Unauthorized("微信小程序凭据未配置")

    query = urllib.parse.urlencode(
        {
            "appid": settings.wechat_app_id,
            "secret": settings.wechat_app_secret,
            "js_code": code,
            "grant_type": "authorization_code",
        }
    )
    with urllib.request.urlopen(f"{CODE2SESSION_URL}?{query}", timeout=5) as resp:
        payload = resp.read().decode("utf-8")

    import json

    data = json.loads(payload)
    if data.get("errcode"):
        # 记录微信原始错误码与描述（errmsg 不含 session_key，可安全落日志）
        logger.warning(
            "jscode2session 失败: errcode=%s errmsg=%s",
            data.get("errcode"),
            data.get("errmsg"),
        )
        raise Unauthorized(f"微信登录失败：{data.get('errmsg')}")
    if not data.get("openid"):
        raise Unauthorized("微信登录失败：未返回 openid")
    return data
