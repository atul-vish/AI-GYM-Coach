"""Tests run on a throwaway Postgres on this computer, never on DATABASE_URL."""
import sys
from pathlib import Path

import pixeltable_pgserver
import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402


@pytest.fixture(scope="session")
def pg_url(tmp_path_factory):
    server = pixeltable_pgserver.get_server(tmp_path_factory.mktemp("pg"), cleanup_mode="delete")
    yield server.get_uri()
    db.configure("")
    server.cleanup()


@pytest.fixture(autouse=True)
def fresh_db(pg_url):
    db.configure(pg_url)
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
