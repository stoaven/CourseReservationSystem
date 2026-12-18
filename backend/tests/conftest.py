"""pytest 夹具。

测试默认跑在 SQLite 上（无需外部服务）；生产使用 MySQL。
关键并发原语 `UPDATE ... WHERE used < capacity` 与唯一索引在两者上语义一致。

用文件型 SQLite 而非 `:memory:`：FastAPI 的 TestClient 在工作线程里访问数据库，
`:memory:` 会让每个连接拿到互不相干的空库。
"""

import base64
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

os.environ.setdefault(
    "ENCRYPTION_KEY", base64.b64encode(b"rowing-test-key-" + b"0" * 16).decode()
)
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///./.pytest_rowing.db")

from app.config import get_settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


def _test_database_url() -> str:
    """测试库连接串。

    优先级：环境变量 TEST_DATABASE_URL > backend/.env.test > SQLite。
    放在配置文件里而不是命令行上，命令行只留 `pytest`。
    """
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    env_file = Path(__file__).resolve().parent.parent / ".env.test"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("TEST_DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return "sqlite+pysqlite:///./.pytest_rowing.db"


TEST_DATABASE_URL = _test_database_url()

# check_same_thread 只�� SQLite 有意义；MySQL 传了会报 TypeError
_connect_args = (
    {"check_same_thread": False}
    if TEST_DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args=_connect_args,
    future=True,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    db_path = TEST_DATABASE_URL.replace("sqlite+pysqlite:///", "")
    if db_path.endswith(".db") and os.path.exists(db_path):
        os.remove(db_path)


@pytest.fixture(autouse=True)
def _clean_tables():
    """每个用例前清空表，保证用例之间互不影响。"""
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(text(f"DELETE FROM {table.name}"))
    yield


@pytest.fixture(autouse=True)
def _reset_login_limiter():
    """登录限流按来源 IP 计数，整套测试都来自同一个 testclient，每例清零。"""
    from app.security.login_limiter import reset_login_limiter

    reset_login_limiter()
    yield


@pytest.fixture
def db() -> Session:
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def client(db: Session):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


ADMIN_PHONE = "13900000000"
ADMIN_PASSWORD = "s3cret-pass"


@pytest.fixture
def admin_staff(db: Session):
    """一个带管理位的在用账号（密码 s3cret-pass）。"""
    import datetime as dt

    from app.services import members as member_service

    m = member_service.create_member(
        db,
        name="管理员",
        id_type="id_card",
        id_number="330106199001010000",
        phone=ADMIN_PHONE,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2030, 12, 31),
        is_coach=False,
        role_bits=5,
        password=ADMIN_PASSWORD,
    )
    m.status = "active"
    db.commit()
    return m


@pytest.fixture
def admin_client(client: TestClient, admin_staff):
    resp = client.post(
        "/api/admin/login", json={"phone": ADMIN_PHONE, "password": ADMIN_PASSWORD}
    )
    assert resp.status_code == 200, resp.text
    return client


@pytest.fixture(scope="session")
def settings():
    return get_settings()
