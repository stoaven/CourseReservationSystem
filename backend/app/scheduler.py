"""常驻定时任务：滚动生成未来 N 天的可约时间片。"""

import logging

from apscheduler.schedulers.background import BackgroundScheduler

logger = logging.getLogger("rowing.scheduler")

_scheduler: BackgroundScheduler | None = None


def _generate_slots_job() -> None:
    """每日执行的时间片生成任务。失败只记录日志，不影响进程。"""
    try:
        from app.db import session_scope
        from app.services.scheduling import (
            DEFAULT_HORIZON_DAYS,
            generate_upcoming_slots,
        )

        with session_scope() as db:
            count = generate_upcoming_slots(db, DEFAULT_HORIZON_DAYS)
        logger.info("时间片生成完成，新增 %s 条", count)
    except Exception:  # noqa: BLE001 - 定时任务不应打断进程
        logger.exception("时间片生成失败")


def _reset_safety_job() -> None:
    """每日重置所有会员的安全须知确认。失败只记录日志，不影响进程。"""
    try:
        from app.db import session_scope
        from app.services.members import reset_safety_confirmations

        with session_scope() as db:
            count = reset_safety_confirmations(db)
        logger.info("安全须知确认已重置，涉及 %s 名会员", count)
    except Exception:  # noqa: BLE001 - 定时任务不应打断进程
        logger.exception("安全须知确认重置失败")


def _purge_messages_job() -> None:
    """每日清理过期个人消息。失败只记录日志，不影响进程。"""
    try:
        from app.db import session_scope
        from app.services.messages import MESSAGE_RETENTION_DAYS, purge_old_messages

        with session_scope() as db:
            count = purge_old_messages(db, MESSAGE_RETENTION_DAYS)
        logger.info("过期消息清理完成，删除 %s 条", count)
    except Exception:  # noqa: BLE001 - 定时任务不应打断进程
        logger.exception("过期消息清理失败")


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(timezone="Asia/Shanghai")
    _scheduler.add_job(
        _generate_slots_job,
        "cron",
        hour=3,
        minute=17,
        id="generate_time_slots",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _reset_safety_job,
        "cron",
        hour=2,
        minute=0,
        id="reset_safety_confirmations",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    _scheduler.add_job(
        _purge_messages_job,
        "cron",
        hour=3,
        minute=43,
        id="purge_old_messages",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    _scheduler.start()
    logger.info("定时任务已启动")


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
