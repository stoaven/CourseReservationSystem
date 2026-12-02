"""敏感字段的加密与脱敏。

证件号与紧急联系人电话用 AES-GCM 加密后入库。密钥来自环境变量，
不写入代码库、不写入数据库、不写入镜像。
"""

import base64
import hashlib
import hmac
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings
from app.errors import AppError

_PREFIX = "gcm:"


def _load_key() -> bytes:
    raw = get_settings().encryption_key
    if not raw:
        raise AppError(
            "缺少加密密钥：请配置环境变量 ENCRYPTION_KEY（BASE64 编码的 32 字节）",
            code=50001,
            http_status=500,
        )
    try:
        key = base64.b64decode(raw)
    except Exception as exc:  # noqa: BLE001
        raise AppError("加密密钥格式错误：需要 BASE64 编码", code=50002, http_status=500) from exc
    if len(key) != 32:
        raise AppError("加密密钥长度错误：需要 32 字节", code=50003, http_status=500)
    return key


def encrypt(plaintext: str | None) -> str | None:
    """加密。随机 nonce，同一明文每次结果不同。"""
    if plaintext is None:
        return None
    key = _load_key()
    nonce = os.urandom(12)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext.encode("utf-8"), None)
    return _PREFIX + base64.b64encode(nonce + ciphertext).decode("ascii")


def decrypt(token: str | None) -> str | None:
    """解密。"""
    if token is None:
        return None
    if not token.startswith(_PREFIX):
        # 兼容未加密的历史数据
        return token
    key = _load_key()
    raw = base64.b64decode(token[len(_PREFIX) :])
    nonce, ciphertext = raw[:12], raw[12:]
    return AESGCM(key).decrypt(nonce, ciphertext, None).decode("utf-8")


def blind_index(value: str | None, scope: str = "") -> str | None:
    """盲索引：HMAC-SHA256(密钥, scope|值)。

    加密后密文每次都不同，无法用唯一索引挡住重复证件号；
    用盲索引做唯一约束与精确匹配，密文本身只用于展示与解密。
    """
    if value is None:
        return None
    key = _load_key()
    mac = hmac.new(key, f"{scope}|{value}".encode(), hashlib.sha256).hexdigest()
    return mac


def mask_id_number(id_number: str | None) -> str | None:
    """身份证/护照号脱敏：保留前 4 位与后 4 位。"""
    if not id_number:
        return None
    if len(id_number) <= 8:
        return id_number[0] + "*" * (len(id_number) - 1)
    return f"{id_number[:4]}{'*' * (len(id_number) - 8)}{id_number[-4:]}"


def mask_phone(phone: str | None) -> str | None:
    """手机号脱敏：保留前 3 位与后 4 位。"""
    if not phone:
        return None
    if len(phone) < 7:
        return phone[0] + "*" * (len(phone) - 1)
    return f"{phone[:3]}{'*' * (len(phone) - 7)}{phone[-4:]}"
