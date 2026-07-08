import logging
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


from src.backend.core import database  # noqa: E402


def test_migrate_database_does_not_warn_for_current_schema(tmp_path, monkeypatch, caplog):
    db_path = tmp_path / "experiments.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session_local)
    database.Base.metadata.create_all(bind=engine)

    with caplog.at_level(logging.WARNING, logger="src.backend.core.database"):
        database.migrate_database()

    assert "Failed to add" not in caplog.text
