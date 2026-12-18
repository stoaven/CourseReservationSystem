"""应用配置：全部来自环境变量，不入库、不进代码库。"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "赛艇俱乐部约课系统"
    debug: bool = False

    # 数据库
    database_url: str = "mysql+pymysql://root@127.0.0.1:3306/rowing?charset=utf8mb4"

    # 敏感字段加密密钥（BASE64 编码的 32 字节）。生产环境必须由环境变量注入。
    encryption_key: str = ""

    # 微信小程序
    wechat_app_id: str = ""
    wechat_app_secret: str = ""

    # 课次滚动生成天数
    slot_horizon_days: int = 14

    # 管理后台 Cookie 是否带 Secure（本地 HTTP 调试为 false，生产 .env 设 true）
    admin_cookie_secure: bool = False

    # 响应体包装
    response_code_ok: int = 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
