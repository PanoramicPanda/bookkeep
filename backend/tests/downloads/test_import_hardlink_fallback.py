"""
Regression test: importing a downloaded *directory* when hardlinking fails
(e.g. EXDEV because the download and library folders are separate mounts)
must fall back to a full copy instead of failing with FileExistsError.
"""
import errno
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.downloads.orchestrator import DownloadOrchestrator
from app.models import AppSettings, Book, DownloadTask


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_directory_import_falls_back_to_copy_when_hardlink_fails(db, tmp_path, monkeypatch):
    source = tmp_path / "downloads" / "Some Audiobook"
    source.mkdir(parents=True)
    (source / "part1.mp3").write_bytes(b"one")
    (source / "part2.mp3").write_bytes(b"two")

    library = tmp_path / "library"
    library.mkdir()

    book = Book(title="Some Audiobook", author="Someone")
    db.add(book)
    db.add(AppSettings(key="audiobook_download_path", value=str(library)))
    db.commit()

    task = DownloadTask(book_id=book.id, format="audiobook", source="manual", state="complete")
    db.add(task)
    db.commit()

    def cross_device_link(src, dst, *args, **kwargs):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(os, "link", cross_device_link)

    orchestrator = DownloadOrchestrator(db_session=db)
    dest = orchestrator._copy_to_destination(task, str(source), db)

    assert dest == str(library / "Some Audiobook")
    assert (library / "Some Audiobook" / "part1.mp3").read_bytes() == b"one"
    assert (library / "Some Audiobook" / "part2.mp3").read_bytes() == b"two"
    assert task.import_status == "imported"
