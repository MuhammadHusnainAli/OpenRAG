"""Transactional email (verification / password reset).

If ``SMTP_HOST`` is unset (local dev), the link is logged instead of sent so the
flow still works without a mail server.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from email.message import EmailMessage

import aiosmtplib

from app.config import get_settings
from app.core.logging import get_logger

log = get_logger("email")
_tasks: set[asyncio.Task] = set()  # strong refs: the loop only keeps weak ones


def send_in_background(coro: Coroutine) -> None:
    """Send without blocking the request: an SMTP outage must not fail sign-up, and
    response time must not reveal whether an address has an account."""

    async def _guarded() -> None:
        try:
            await coro
        except Exception as exc:  # noqa: BLE001
            log.error("email.send_failed", error=type(exc).__name__)

    task = asyncio.create_task(_guarded())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _send(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host:
        if settings.is_production:  # the body holds a live token — never log it here
            log.error("email.smtp_not_configured", subject=subject)
        else:
            log.info("email.dev_no_smtp", to=to, subject=subject, body=body)
        return

    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    await aiosmtplib.send(
        msg,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.smtp_password,
        start_tls=True,
        timeout=20,
    )
    log.info("email.sent", to=to, subject=subject)


async def send_verification_email(to: str, token: str) -> None:
    origin = get_settings().cors_origins[0].rstrip("/")
    link = f"{origin}/verify-email?token={token}"
    await _send(
        to,
        "Verify your OpenRAG account",
        f"Welcome to OpenRAG!\n\nConfirm your email address:\n{link}\n\n"
        "This link expires in 24 hours.",
    )


async def send_invite_email(to: str, link: str, company: str) -> None:
    await _send(
        to,
        f"Join {' '.join(company.split())} on OpenRAG",
        f"You have been invited to {company} on OpenRAG.\n\nCreate your account:\n{link}\n\n"
        "The link only works with this email address and expires in 7 days.",
    )


async def send_password_reset_email(to: str, token: str) -> None:
    """Links to the frontend, which collects the new password and POSTs the token to
    ``/api/auth/password-reset/confirm``."""
    origin = get_settings().cors_origins[0].rstrip("/")
    link = f"{origin}/reset-password?token={token}"
    await _send(
        to,
        "Reset your OpenRAG password",
        f"If you requested a password reset, use this link:\n{link}\n\n"
        "If you didn't, you can ignore this email. The link expires in 1 hour.",
    )
