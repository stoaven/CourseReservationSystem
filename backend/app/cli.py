"""命令行工具。

    python -m app.cli create-admin --phone 13900000000 --name 管理员 --password '你的密码'
    python -m app.cli set-password --phone 13900000000 --password '新密码'
    python -m app.cli list-staff
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from app.db import session_scope
from app.models import ROLE_ADMIN, Member
from app.security.password import hash_password


def _read_password(args) -> str:
    """没给 --password 就交互式输入，避免密码出现在命令行与进程列表里。"""
    if getattr(args, "password", None):
        return args.password
    return getpass.getpass("请输入密码（不会回显）: ")


def create_admin(args) -> int:
    password = _read_password(args)
    import datetime as dt

    with session_scope() as db:
        existing = db.scalars(select(Member).where(Member.phone == args.phone)).first()
        if existing is not None:
            print(f"手机号 {args.phone} 已存在（{existing.name}）")
            return 1
        member = Member(
            name=args.name,
            id_type="id_card",
            id_number_enc="",
            id_number_hash=f"staff-{args.phone}",
            phone=args.phone,
            # 管理员账号不是普通会员，有效期给十年，不影响后台使用
            membership_start=dt.date.today(),
            membership_end=dt.date.today() + dt.timedelta(days=3650),
            role_bits=ROLE_ADMIN,
            status="active",
            password_hash=hash_password(password),
        )
        db.add(member)
        db.flush()
        print(f"已创建管理员 {member.name}（id={member.id}, 手机号 {member.phone}）")
        return 0


def set_password(args) -> int:
    password = _read_password(args)
    with session_scope() as db:
        member = db.scalars(select(Member).where(Member.phone == args.phone)).first()
        if member is None:
            print(f"找不到手机号 {args.phone} 对应的会员")
            return 1
        member.password_hash = hash_password(password)
        db.flush()
        print(f"已更新 {member.name} 的密码")
        return 0


def list_staff(args) -> int:
    from app.models import ROLE_ADMIN, ROLE_COACH

    with session_scope() as db:
        rows = db.scalars(
            select(Member).where(
                Member.role_bits.bitwise_and(ROLE_ADMIN | ROLE_COACH) != 0
            )
        ).all()
        if not rows:
            print("还没有教练/运营账号")
            return 0
        for m in rows:
            has_pw = "已设密码" if m.password_hash else "未设密码"
            roles = []
            if m.role_bits & ROLE_ADMIN:
                roles.append("管理")
            if m.role_bits & ROLE_COACH:
                roles.append("教练")
            print(
                f"  id={m.id} {m.name} {m.phone} [{'/'.join(roles) or '无角色'}] [{has_pw}]"
            )
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("create-admin", help="创建管理员账号")
    p.add_argument("--phone", required=True)
    p.add_argument("--name", default="管理员")
    # 不给 --password 则交互式输入（getpass，不回显）
    p.add_argument("--password")
    p.set_defaults(func=create_admin)

    p = sub.add_parser("set-password", help="重置某个账号的密码")
    p.add_argument("--phone", required=True)
    p.add_argument("--password")
    p.set_defaults(func=set_password)

    p = sub.add_parser("list-staff", help="列出教练/运营账号")
    p.set_defaults(func=list_staff)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
