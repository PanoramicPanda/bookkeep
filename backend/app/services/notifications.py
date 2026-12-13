"""
Outgoing notifications through an Apprise API server.

Bookkeep posts to a stateful Apprise API endpoint (for example
http://apprise:8000/notify/bookkeep), so where notifications end up
(Discord, ntfy, email...) is configured in Apprise, not here.

Sending never raises: a broken notifier must not break making a request.
"""
import asyncio
from typing import Any, Dict, List, Optional

import httpx
import structlog
from sqlalchemy.orm import Session

from app import models

logger = structlog.get_logger()

# AppSettings keys (each can also be set with the upper-case env var)
NOTIFY_APPRISE_URL = "notify_apprise_url"
NOTIFY_ON_NEW_REQUEST = "notify_on_new_request"
NOTIFY_PUBLIC_URL = "notify_public_url"
NOTIFY_APPRISE_TAG = "notify_apprise_tag"

FORMAT_LABELS = {"ebook": "eBook", "audiobook": "Audiobook"}

# Keep references so fire-and-forget tasks are not garbage collected mid-send
_pending_tasks: set = set()


def _setting(db: Session, key: str) -> Optional[str]:
    from app.routers.settings import get_setting_value
    return get_setting_value(db, key)


def get_notification_config(db: Session) -> Dict[str, Any]:
    return {
        "apprise_url": _setting(db, NOTIFY_APPRISE_URL) or "",
        "on_new_request": (_setting(db, NOTIFY_ON_NEW_REQUEST) or "false").lower() == "true",
        "public_url": (_setting(db, NOTIFY_PUBLIC_URL) or "").rstrip("/"),
        "tag": _setting(db, NOTIFY_APPRISE_TAG) or "",
    }


async def send_apprise(url: str, title: str, body: str, tag: str = "", notify_type: str = "info") -> bool:
    """POST one notification to an Apprise API URL. Returns True on success."""
    payload: Dict[str, Any] = {
        "title": title,
        "body": body,
        "type": notify_type,
        "format": "markdown",
    }
    if tag:
        payload["tag"] = tag
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(url, json=payload)
        if response.status_code >= 400:
            logger.warning("notification_failed", status_code=response.status_code,
                           response=response.text[:200])
            return False
        logger.info("notification_sent", title=title)
        return True
    except httpx.HTTPError as e:
        logger.warning("notification_failed", error=str(e))
        return False


def _fire_and_forget(coro) -> None:
    try:
        task = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        # No running loop (e.g. called from sync code); skip rather than block.
        coro.close()
        return
    _pending_tasks.add(task)
    task.add_done_callback(_pending_tasks.discard)


def _book_link(config: Dict[str, Any], book: models.Book) -> Optional[str]:
    if config["public_url"] and book.hardcover_id:
        return f"{config['public_url']}/book/{book.hardcover_id}"
    return None


def build_new_request_message(
    config: Dict[str, Any],
    user: models.User,
    book: models.Book,
    formats: List[str],
    status: str,
    notes: Optional[str] = None,
) -> Dict[str, str]:
    format_text = " + ".join(FORMAT_LABELS.get(f, f) for f in formats)
    title = f"New {format_text} request: {book.title}"
    lines = [
        f"**{book.title}** by {book.author}",
        f"Requested by **{user.username}** ({format_text})",
        "Auto-approved" if status in ("approved", "processing") else "Waiting for approval",
    ]
    if notes:
        lines.append(f"Note: {notes}")
    link = _book_link(config, book)
    if link:
        lines.append(f"[Open in Bookkeep]({link})")
    return {"title": title, "body": "\n".join(lines)}


def notify_new_request(db: Session, request: models.BookRequest) -> None:
    """Queue a 'new request' notification if notifications are switched on."""
    try:
        config = get_notification_config(db)
        if not (config["on_new_request"] and config["apprise_url"]):
            return
        message = build_new_request_message(
            config, request.user, request.book, [request.format], request.status, request.notes
        )
    except Exception as e:  # never break request creation
        logger.warning("notification_build_failed", error=str(e))
        return
    _fire_and_forget(send_apprise(config["apprise_url"], message["title"], message["body"], config["tag"]))


def notify_series_request(
    db: Session, user: models.User, series_name: str, format_type: str, books: List[models.Book]
) -> None:
    """Queue one summary notification for a whole-series request."""
    if not books:
        return
    try:
        config = get_notification_config(db)
        if not (config["on_new_request"] and config["apprise_url"]):
            return
        label = FORMAT_LABELS.get(format_type, format_type)
        title = f"New series request: {series_name} ({len(books)} {label}s)"
        lines = [f"Requested by **{user.username}**"]
        for book in books[:15]:
            link = _book_link(config, book)
            lines.append(f"- [{book.title}]({link})" if link else f"- {book.title}")
        if len(books) > 15:
            lines.append(f"- ...and {len(books) - 15} more")
        body = "\n".join(lines)
    except Exception as e:
        logger.warning("notification_build_failed", error=str(e))
        return
    _fire_and_forget(send_apprise(config["apprise_url"], title, body, config["tag"]))
