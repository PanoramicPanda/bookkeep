"""Admin manual availability and Audiobookshelf linking."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import database, models
from app.auth import get_current_user, require_admin
from app.routers import books as books_router
from app.routers import audiobookshelf as abs_router
from app.services.manual_availability import abs_item_formats


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    database.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _admin(db):
    admin = models.User(username="admin", email="a@example.com", is_admin=True, is_active=True)
    db.add(admin)
    db.commit()
    return admin


def _client(db, user):
    app = FastAPI()
    app.include_router(books_router.router, prefix="/api/books")
    app.dependency_overrides[database.get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_admin] = lambda: user
    return TestClient(app)


def _book(db, **kwargs):
    book = models.Book(title="Some Book", author="Some Author", **kwargs)
    db.add(book)
    db.commit()
    return book


def _request(db, book, user, fmt, status="pending"):
    req = models.BookRequest(book_id=book.id, user_id=user.id, format=fmt, status=status)
    db.add(req)
    db.commit()
    return req


def test_mark_available_sets_flags_and_closes_requests(db):
    admin = _admin(db)
    book = _book(db)
    ebook_req = _request(db, book, admin, "ebook")
    audio_req = _request(db, book, admin, "audiobook")

    resp = _client(db, admin).put(f"/api/books/{book.id}/availability/ebook")

    assert resp.status_code == 200
    assert resp.json()["updated_requests"] == 1
    db.refresh(book)
    db.refresh(ebook_req)
    db.refresh(audio_req)
    assert book.ebook_available and book.ebook_manually_available
    assert not book.audiobook_available
    assert ebook_req.status == "available"
    assert audio_req.status == "pending"


def test_manual_mark_survives_refresh(db, monkeypatch):
    admin = _admin(db)
    book = _book(db)
    client = _client(db, admin)
    client.put(f"/api/books/{book.id}/availability/audiobook")

    # No sources configured: a refresh finds nothing, but the manual mark stays.
    resp = client.post(f"/api/books/{book.id}/refresh")
    assert resp.status_code == 200
    db.refresh(book)
    assert book.audiobook_available is True
    assert book.ebook_available is False


def test_clear_availability_removes_manual_mark_and_abs_link(db):
    admin = _admin(db)
    book = _book(db, audiobookshelf_id="li_1")
    client = _client(db, admin)
    client.put(f"/api/books/{book.id}/availability/audiobook")

    resp = client.delete(f"/api/books/{book.id}/availability/audiobook")

    assert resp.status_code == 200
    db.refresh(book)
    assert book.audiobook_available is False
    assert book.audiobook_manually_available is False
    assert book.audiobookshelf_id is None


def test_unknown_format_is_rejected(db):
    admin = _admin(db)
    book = _book(db)
    resp = _client(db, admin).put(f"/api/books/{book.id}/availability/vinyl")
    assert resp.status_code == 422


def test_link_audiobookshelf_item(db, monkeypatch):
    admin = _admin(db)
    other = models.Book(title="Wrong Match", author="X", audiobookshelf_id="li_42")
    db.add(other)
    book = _book(db)
    req = _request(db, book, admin, "audiobook", status="approved")

    server = models.AudiobookshelfServer(name="abs", url="http://abs", api_key="k", is_default=True)
    monkeypatch.setattr(abs_router, "get_default_audiobookshelf_server", lambda _db: server)

    async def fake_get_item(_server, item_id):
        assert item_id == "li_42"
        return {"id": "li_42", "media": {"numAudioFiles": 3, "ebookFormat": None, "metadata": {}}}

    monkeypatch.setattr(abs_router, "get_audiobookshelf_item", fake_get_item)

    resp = _client(db, admin).put(f"/api/books/{book.id}/audiobookshelf", json={"item_id": "li_42"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["unlinked_book_id"] == other.id
    db.refresh(book)
    db.refresh(other)
    db.refresh(req)
    assert book.audiobookshelf_id == "li_42"
    assert other.audiobookshelf_id is None
    assert book.audiobook_available and book.audiobook_manually_available
    assert not book.ebook_available
    assert req.status == "available"


def test_get_book_by_hardcover_id(db):
    admin = _admin(db)
    book = _book(db, hardcover_id=1234)
    client = _client(db, admin)
    assert client.get("/api/books/by-hardcover/1234").json()["id"] == book.id
    assert client.get("/api/books/by-hardcover/999").status_code == 404


@pytest.mark.parametrize(
    "media, expected",
    [
        ({"numAudioFiles": 2}, {"audiobook": True, "ebook": False}),
        ({"ebookFormat": "epub"}, {"audiobook": False, "ebook": True}),
        ({"audioFiles": [{}], "ebookFile": {"ino": 1}}, {"audiobook": True, "ebook": True}),
        ({}, {"audiobook": False, "ebook": False}),
    ],
)
def test_abs_item_formats(media, expected):
    assert abs_item_formats({"media": media}) == expected
