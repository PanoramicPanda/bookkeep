"""
Outgoing notifications through an Apprise API server.

Bookkeep posts to a stateful Apprise API endpoint (for example
http://apprise:8000/notify/bookkeep), so where notifications end up
(Discord, ntfy, email...) is configured in Apprise, not here.

With "rich embed" on, messages use the marker lines understood by the
discordembed:// Apprise plugin: a standalone [[label:...]] line becomes
the embed author, [[color:RRGGBB]] its colour, the last standalone
[text](url) line its title link, and an attached image its thumbnail.
Leave it off for plain Apprise targets, which would show those lines
as text.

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
NOTIFY_RICH_EMBED = "notify_rich_embed"

FORMAT_LABELS = {"ebook": "eBook", "audiobook": "Audiobook"}
# Same palette as the notifier bridge's Audiobookshelf source
FORMAT_COLORS = {"audiobook": "F59E0B", "ebook": "10B981", "both": "8B5CF6"}

MAX_COVER_BYTES = 5 * 1024 * 1024

# Keep references so fire-and-forget tasks are not garbage collected mid-send
_pending_tasks: set = set()


def _setting(db: Session, key: str) -> Optional[str]:
    from app.routers.settings import get_setting_value
    return get_setting_value(db, key)


def _is_true(value: Optional[str]) -> bool:
    return (value or "false").strip().lower() == "true"


def get_notification_config(db: Session) -> Dict[str, Any]:
    return {
        "apprise_url": _setting(db, NOTIFY_APPRISE_URL) or "",
        "on_new_request": _is_true(_setting(db, NOTIFY_ON_NEW_REQUEST)),
        "public_url": (_setting(db, NOTIFY_PUBLIC_URL) or "").rstrip("/"),
        "tag": _setting(db, NOTIFY_APPRISE_TAG) or "",
        "rich_embed": _is_true(_setting(db, NOTIFY_RICH_EMBED)),
    }


async def _fetch_image(client: httpx.AsyncClient, url: str) -> Optional[Dict[str, Any]]:
    """Download an image to attach (used as the embed thumbnail). None on any failure."""
    try:
        response = await client.get(url, follow_redirects=True)
        content_type = response.headers.get("content-type", "").split(";")[0].strip()
        if response.status_code != 200 or not content_type.startswith("image/"):
            return None
        if len(response.content) > MAX_COVER_BYTES:
            return None
        extension = content_type.split("/")[-1].replace("jpeg", "jpg") or "jpg"
        return {"filename": f"cover.{extension}", "content": response.content, "content_type": content_type}
    except httpx.HTTPError as e:
        logger.info("notification_cover_fetch_failed", error=str(e))
        return None


async def send_apprise(
    url: str,
    title: str,
    body: str,
    tag: str = "",
    notify_type: str = "info",
    image_url: Optional[str] = None,
) -> bool:
    """POST one notification to an Apprise API URL. Returns True on success."""
    fields: Dict[str, Any] = {
        "title": title,
        "body": body,
        "type": notify_type,
        "format": "markdown",
    }
    if tag:
        fields["tag"] = tag
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            image = await _fetch_image(client, image_url) if image_url else None
            if image:
                response = await client.post(
                    url,
                    data=fields,
                    files=[("attach", (image["filename"], image["content"], image["content_type"]))],
                )
            else:
                response = await client.post(url, json=fields)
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
) -> Dict[str, Any]:
    format_text = " + ".join(FORMAT_LABELS.get(f, f) for f in formats)
    status_text = "Auto-approved" if status in ("approved", "processing") else "Waiting for approval"
    link = _book_link(config, book)

    if config.get("rich_embed"):
        color_key = formats[0] if len(formats) == 1 else "both"
        lines = [
            f"[[label:New {format_text} Request]]",
            f"[[color:{FORMAT_COLORS.get(color_key, FORMAT_COLORS['both'])}]]",
            f"**Author:** {book.author}",
            f"**Requested by:** {user.username}",
            f"**Status:** {status_text}",
        ]
        if notes:
            lines.append(f"**Note:** {notes}")
        if link:
            lines.extend(["", f"[Open in Bookkeep]({link})"])
        return {"title": book.title, "body": "\n".join(lines), "image_url": book.cover_url}

    lines = [
        f"**{book.title}** by {book.author}",
        f"Requested by **{user.username}** ({format_text})",
        status_text,
    ]
    if notes:
        lines.append(f"Note: {notes}")
    if link:
        lines.append(f"[Open in Bookkeep]({link})")
    return {"title": f"New {format_text} request: {book.title}", "body": "\n".join(lines), "image_url": None}


def build_series_request_message(
    config: Dict[str, Any],
    user: models.User,
    series_name: str,
    format_type: str,
    books: List[models.Book],
) -> Dict[str, Any]:
    label = FORMAT_LABELS.get(format_type, format_type)
    items = []
    for book in books[:15]:
        link = _book_link(config, book)
        items.append(f"- [{book.title}]({link})" if link else f"- {book.title}")
    if len(books) > 15:
        items.append(f"- ...and {len(books) - 15} more")

    if config.get("rich_embed"):
        lines = [
            f"[[label:New {label} Series Request]]",
            f"[[color:{FORMAT_COLORS.get(format_type, FORMAT_COLORS['both'])}]]",
            f"**Requested by:** {user.username}",
            f"**Books:** {len(books)}",
            "",
            *items,
        ]
        return {"title": series_name, "body": "\n".join(lines), "image_url": books[0].cover_url}

    lines = [f"Requested by **{user.username}**", *items]
    return {
        "title": f"New series request: {series_name} ({len(books)} {label}s)",
        "body": "\n".join(lines),
        "image_url": None,
    }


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
    _fire_and_forget(send_apprise(
        config["apprise_url"], message["title"], message["body"], config["tag"],
        image_url=message["image_url"],
    ))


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
        message = build_series_request_message(config, user, series_name, format_type, books)
    except Exception as e:
        logger.warning("notification_build_failed", error=str(e))
        return
    _fire_and_forget(send_apprise(
        config["apprise_url"], message["title"], message["body"], config["tag"],
        image_url=message["image_url"],
    ))
