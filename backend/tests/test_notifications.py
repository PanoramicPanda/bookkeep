"""Request notifications through Apprise."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.auth import require_admin
from app.database import Base, get_db
from app.routers import settings as settings_router
from app.services import notifications


@pytest.fixture
def db(monkeypatch):
    for key in ("NOTIFY_APPRISE_URL", "NOTIFY_ON_NEW_REQUEST", "NOTIFY_PUBLIC_URL", "NOTIFY_APPRISE_TAG"):
        monkeypatch.delenv(key, raising=False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _setup(db, enabled=True):
    from app.routers.settings import set_setting_value
    set_setting_value(db, "notify_apprise_url", "http://apprise:8000/notify/bookkeep")
    set_setting_value(db, "notify_on_new_request", "true" if enabled else "false")
    set_setting_value(db, "notify_public_url", "https://requests.example.com/")
    user = models.User(username="reader", email="r@example.com", is_active=True)
    book = models.Book(title="Dune", author="Frank Herbert", hardcover_id=312460)
    db.add_all([user, book])
    db.commit()
    req = models.BookRequest(book_id=book.id, user_id=user.id, format="audiobook", status="pending", notes="please")
    db.add(req)
    db.commit()
    db.refresh(req)
    return req


def _capture(monkeypatch):
    sent = []

    async def fake_send(url, title, body, tag="", notify_type="info"):
        sent.append({"url": url, "title": title, "body": body, "tag": tag})
        return True

    monkeypatch.setattr(notifications, "send_apprise", fake_send)
    return sent


def test_new_request_notification_is_sent(db, monkeypatch):
    sent = _capture(monkeypatch)
    req = _setup(db)

    async def run():
        notifications.notify_new_request(db, req)
        await asyncio.sleep(0)

    asyncio.run(run())

    assert len(sent) == 1
    msg = sent[0]
    assert msg["url"] == "http://apprise:8000/notify/bookkeep"
    assert msg["title"] == "New Audiobook request: Dune"
    assert "**reader**" in msg["body"]
    assert "Waiting for approval" in msg["body"]
    assert "Note: please" in msg["body"]
    assert "https://requests.example.com/book/312460" in msg["body"]


def test_no_notification_when_disabled(db, monkeypatch):
    sent = _capture(monkeypatch)
    req = _setup(db, enabled=False)

    async def run():
        notifications.notify_new_request(db, req)
        await asyncio.sleep(0)

    asyncio.run(run())
    assert sent == []


def test_series_notification_summarises_books(db, monkeypatch):
    sent = _capture(monkeypatch)
    req = _setup(db)
    books = [models.Book(title=f"Book {i}", author="A") for i in range(20)]

    async def run():
        notifications.notify_series_request(db, req.user, "The Saga", "ebook", books)
        await asyncio.sleep(0)

    asyncio.run(run())
    assert sent[0]["title"] == "New series request: The Saga (20 eBooks)"
    assert "...and 5 more" in sent[0]["body"]


def test_settings_endpoints(db):
    admin = models.User(username="admin", email="a@example.com", is_admin=True, is_active=True)
    db.add(admin)
    db.commit()
    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_admin] = lambda: admin
    client = TestClient(app)

    resp = client.put("/api/settings/notifications", json={
        "apprise_url": "http://apprise:8000/notify/bookkeep",
        "on_new_request": True,
    })
    assert resp.status_code == 200, resp.text
    assert resp.json()["on_new_request"] is True
    assert resp.json()["apprise_url"] == "http://apprise:8000/notify/bookkeep"

    # The URL can carry a key, so it is stored encrypted.
    stored = db.query(models.AppSettings).filter(models.AppSettings.key == "notify_apprise_url").one()
    assert stored.value != "http://apprise:8000/notify/bookkeep"

    bad = client.put("/api/settings/notifications", json={"apprise_url": "apprise:8000"})
    assert bad.status_code == 400
