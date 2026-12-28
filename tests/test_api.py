from contextlib import contextmanager
from datetime import datetime
from unittest.mock import patch

import pymysql
import pytest
from fastapi.testclient import TestClient

from app.cleanup import delete_expired_complaints
from app.database import get_db
from app.main import app


@pytest.fixture(autouse=True)
def disable_live_cleanup():
    """Prevent unit tests from running DELETE queries against the real database."""
    with patch("app.cleanup.delete_expired_complaints", return_value=0):
        yield


class FakeCursor:
    def __init__(self, fetchone_results=None, fetchall_result=None, lastrowid=1):
        self.fetchone_results = list(fetchone_results or [])
        self.fetchall_result = list(fetchall_result or [])
        self.lastrowid = lastrowid
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        if self.fetchone_results:
            return self.fetchone_results.pop(0)
        return None

    def fetchall(self):
        return self.fetchall_result

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeConnection:
    def __init__(self, cursor: FakeCursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


def _override_db(cursor: FakeCursor):
    def _dep():
        yield FakeConnection(cursor)

    return _dep


def test_root_returns_service_info():
    with patch("app.main.init_pool"):
        with TestClient(app) as client:
            res = client.get("/")
    assert res.status_code == 200
    body = res.json()
    assert body["docs"] == "/docs"
    assert body["health"] == "/health"
    assert "X-Request-ID" in res.headers
    assert res.headers["X-Content-Type-Options"] == "nosniff"


def test_health_ok_and_degraded():
    with patch("app.main.init_pool"):
        with TestClient(app) as client:
            with patch("app.main.check_db_connection", return_value=True):
                ok_res = client.get("/health")
            assert ok_res.status_code == 200
            assert ok_res.json() == {"status": "ok", "database": "connected"}

            with patch("app.main.check_db_connection", return_value=False):
                bad_res = client.get("/health")
            assert bad_res.status_code == 503
            assert bad_res.json() == {"status": "degraded", "database": "unavailable"}


def test_create_complaint_success_and_strips_whitespace():
    created_row = {
        "id": 42,
        "student_name": "Rahul Sharma",
        "room_number": "A-101",
        "category": "Electrical",
        "description": "Fan not working",
        "status": "Pending",
        "submitted_at": datetime(2026, 12, 28, 12, 0, 0),
    }
    cursor = FakeCursor(fetchone_results=[created_row], lastrowid=42)
    app.dependency_overrides[get_db] = _override_db(cursor)
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                res = client.post(
                    "/api/v1/complaints",
                    json={
                        "student_name": "  Rahul Sharma  ",
                        "room_number": "  A-101 ",
                        "category": " Electrical ",
                        "description": "  Fan not working  ",
                    },
                )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 201
    data = res.json()
    assert data["id"] == 42
    assert data["student_name"] == "Rahul Sharma"
    assert data["status"] == "Pending"
    assert cursor.executed[0][1] == (
        "Rahul Sharma",
        "A-101",
        "Electrical",
        "Fan not working",
    )


def test_create_complaint_rejects_blank_fields():
    with patch("app.main.init_pool"):
        with TestClient(app) as client:
            res = client.post(
                "/api/v1/complaints",
                json={
                    "student_name": "   ",
                    "room_number": "A-101",
                    "category": "Water",
                    "description": "Leak",
                },
            )
    assert res.status_code == 422


def test_track_complaints_returns_list():
    rows = [
        {
            "id": 10,
            "student_name": "Rahul Sharma",
            "room_number": "A-101",
            "category": "Plumbing",
            "description": "Tap leaking",
            "status": "In Progress",
            "submitted_at": datetime(2026, 12, 28, 11, 30, 0),
        }
    ]
    cursor = FakeCursor(fetchall_result=rows)
    app.dependency_overrides[get_db] = _override_db(cursor)
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                res = client.get(
                    "/api/v1/complaints",
                    params={"student_name": " rahul sharma ", "room_number": " a-101 "},
                )
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 1
    assert body["complaints"][0]["id"] == 10
    assert cursor.executed[0][1] == ("rahul sharma", "a-101")


def test_track_complaints_empty_and_blank_query():
    cursor = FakeCursor(fetchall_result=[])
    app.dependency_overrides[get_db] = _override_db(cursor)
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                empty_res = client.get(
                    "/api/v1/complaints",
                    params={"student_name": "Nobody", "room_number": "Z-999"},
                )
                blank_res = client.get(
                    "/api/v1/complaints",
                    params={"student_name": "   ", "room_number": "A-101"},
                )
    finally:
        app.dependency_overrides.clear()

    assert empty_res.status_code == 200
    assert empty_res.json() == {"count": 0, "complaints": []}
    assert blank_res.status_code == 422


def test_get_complaint_by_id_found_and_not_found():
    row = {
        "id": 7,
        "student_name": "Asha",
        "room_number": "B-202",
        "category": "Wi-Fi",
        "description": "No signal",
        "status": "Resolved",
        "submitted_at": datetime(2026, 12, 27, 9, 15, 0),
    }
    cursor = FakeCursor(fetchone_results=[row, None])
    app.dependency_overrides[get_db] = _override_db(cursor)
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                found = client.get("/api/v1/complaints/7")
                missing = client.get("/api/v1/complaints/999")
    finally:
        app.dependency_overrides.clear()

    assert found.status_code == 200
    assert found.json()["status"] == "Resolved"
    assert missing.status_code == 404


def test_student_login_roles_and_errors():
    student = {"id": 2, "username": "student", "password": "secret", "role": "student"}
    rector = {"id": 1, "username": "rector", "password": "secret", "role": "rector"}

    cursor = FakeCursor(fetchone_results=[student, student, None, rector])
    app.dependency_overrides[get_db] = _override_db(cursor)
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                ok = client.post(
                    "/api/v1/auth/login",
                    json={"username": "student", "password": "secret"},
                )
                wrong_pw = client.post(
                    "/api/v1/auth/login",
                    json={"username": "student", "password": "wrong"},
                )
                unknown = client.post(
                    "/api/v1/auth/login",
                    json={"username": "ghost", "password": "secret"},
                )
                forbidden = client.post(
                    "/api/v1/auth/login",
                    json={"username": "rector", "password": "secret"},
                )
    finally:
        app.dependency_overrides.clear()

    assert ok.status_code == 200
    assert ok.json() == {
        "id": 2,
        "username": "student",
        "role": "student",
        "message": "Login successful",
    }
    assert wrong_pw.status_code == 401
    assert unknown.status_code == 401
    assert forbidden.status_code == 403


def test_mysql_error_returns_503_without_leaking_details():
    class BrokenCursor:
        def execute(self, query, params=None):
            raise pymysql.OperationalError(2003, "Can't connect to sensitive-host")

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    app.dependency_overrides[get_db] = _override_db(BrokenCursor())
    try:
        with patch("app.main.init_pool"):
            with TestClient(app) as client:
                res = client.get("/api/v1/complaints/1")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 503
    assert "sensitive-host" not in res.text
    assert res.json() == {
        "detail": "Database is temporarily unavailable. Please try again."
    }


def test_delete_expired_complaints_all_statuses():
    class DeleteCursor(FakeCursor):
        def __init__(self, rowcount: int):
            super().__init__()
            self.rowcount = rowcount

    cursor = DeleteCursor(rowcount=5)

    @contextmanager
    def fake_get_db_connection():
        yield FakeConnection(cursor)

    with patch("app.cleanup.get_db_connection", fake_get_db_connection):
        deleted = delete_expired_complaints(retention_days=2, only_resolved=False)

    assert deleted == 5
    query, params = cursor.executed[0]
    assert "DELETE FROM complaints" in query
    assert "INTERVAL %s DAY" in query
    assert "resolved" not in query.lower()
    assert params == (2,)


def test_delete_expired_complaints_only_resolved():
    class DeleteCursor(FakeCursor):
        def __init__(self, rowcount: int):
            super().__init__()
            self.rowcount = rowcount

    cursor = DeleteCursor(rowcount=2)

    @contextmanager
    def fake_get_db_connection():
        yield FakeConnection(cursor)

    with patch("app.cleanup.get_db_connection", fake_get_db_connection):
        deleted = delete_expired_complaints(retention_days=2, only_resolved=True)

    assert deleted == 2
    query, params = cursor.executed[0]
    assert "DELETE FROM complaints" in query
    assert "LOWER(TRIM(status)) = 'resolved'" in query
    assert params == (2,)


def test_delete_expired_complaints_rejects_non_positive_days():
    with pytest.raises(ValueError):
        delete_expired_complaints(retention_days=0)
