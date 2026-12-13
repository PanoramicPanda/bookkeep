"""
Admin overrides for book availability.

Automatic matching (Audiobookshelf, BookLore, Hardcover) misses some books.
Admins can mark a format as available by hand, or link a book to a specific
Audiobookshelf item. Manual marks are stored separately from the computed
flags so that refreshes, syncs and request clean-up never undo them.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable

from sqlalchemy.orm import Session

from app import models

FORMATS = ("ebook", "audiobook")
OPEN_REQUEST_STATUSES = ("pending", "approved", "processing")


def apply_manual_overrides(book: models.Book) -> None:
    """Make sure manually marked formats stay available on the book."""
    if book.ebook_manually_available:
        book.ebook_available = True
    if book.audiobook_manually_available:
        book.audiobook_available = True


def mark_requests_available(db: Session, book: models.Book, formats: Iterable[str]) -> int:
    """Mark open requests for the given formats of this book as available."""
    formats = [f for f in formats if f in FORMATS]
    if not formats:
        return 0

    updated = 0
    requests = db.query(models.BookRequest).filter(
        models.BookRequest.book_id == book.id,
        models.BookRequest.format.in_(formats),
        models.BookRequest.status.in_(OPEN_REQUEST_STATUSES),
    ).all()
    for request in requests:
        request.status = "available"
        request.updated_at = datetime.now(timezone.utc)
        db.add(request)
        updated += 1
    return updated


def set_manual_availability(db: Session, book: models.Book, format_type: str, available: bool) -> int:
    """
    Set or clear the manual mark for one format.

    Marking makes the format available and closes open requests for it.
    Clearing removes the mark and the availability for that format (and, for
    audiobooks, the Audiobookshelf link), so a later sync can re-detect it.
    Returns the number of requests marked available.
    """
    if format_type not in FORMATS:
        raise ValueError(f"Unknown format: {format_type}")

    updated = 0
    if format_type == "ebook":
        book.ebook_manually_available = available
        book.ebook_available = available
    else:
        book.audiobook_manually_available = available
        book.audiobook_available = available
        if not available:
            book.audiobookshelf_id = None

    if available:
        updated = mark_requests_available(db, book, [format_type])

    book.last_refreshed = datetime.now(timezone.utc)
    db.add(book)
    return updated


def abs_item_formats(item: Dict[str, Any]) -> Dict[str, bool]:
    """Work out which formats an Audiobookshelf library item holds.

    Handles both the minified item shape (numAudioFiles, ebookFormat) and the
    expanded shape (audioFiles/tracks, ebookFile).
    """
    media = item.get("media") or {}
    has_audio = bool(
        (media.get("numAudioFiles") or 0) > 0
        or (media.get("numTracks") or 0) > 0
        or media.get("audioFiles")
        or media.get("tracks")
        or (media.get("duration") or 0) > 0
    )
    has_ebook = bool(media.get("ebookFormat") or media.get("ebookFile"))
    return {"audiobook": has_audio, "ebook": has_ebook}


def link_audiobookshelf_item(db: Session, book: models.Book, item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Link a book to an Audiobookshelf item chosen by an admin.

    Any other book linked to the same item is unlinked first (the column is
    unique). Formats the item holds are marked available and kept manually,
    and open requests for them are closed.
    """
    item_id = item.get("id")
    if not item_id:
        raise ValueError("Audiobookshelf item has no id")

    other = db.query(models.Book).filter(
        models.Book.audiobookshelf_id == item_id,
        models.Book.id != book.id,
    ).first()
    if other:
        other.audiobookshelf_id = None
        db.add(other)
        db.flush()

    formats = abs_item_formats(item)
    book.audiobookshelf_id = item_id
    if formats["audiobook"]:
        book.audiobook_manually_available = True
        book.audiobook_available = True
    if formats["ebook"]:
        book.ebook_manually_available = True
        book.ebook_available = True

    available_formats = [f for f in FORMATS if formats[f]]
    updated = mark_requests_available(db, book, available_formats)
    book.last_refreshed = datetime.now(timezone.utc)
    db.add(book)

    return {
        "formats": formats,
        "updated_requests": updated,
        "unlinked_book_id": other.id if other else None,
    }
