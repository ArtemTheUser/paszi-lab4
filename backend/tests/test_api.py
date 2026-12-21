from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine, get_db
from app.main import app, password_hasher
from app.models import User


@pytest.fixture
def database():
    with engine.connect() as connection, connection.begin() as transaction:
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def client(database, monkeypatch):
    def test_db():
        with Session(bind=database, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def credentials():
    return {"login": f"test-{uuid4().hex[:12]}", "password": "Lab4-Test!"}


def test_registration_creates_user_and_argon2id_hash(client, database, credentials):
    result = client.post("/api/register", json=credentials)

    assert result.status_code == 201
    assert result.json() == {
        "message": "Пользователь создан",
        "login": credentials["login"],
        "clearance": "internal",
    }
    assert "lab4_session" in result.cookies
    assert "httponly" in result.headers["set-cookie"].lower()
    assert credentials["password"] not in result.text
    with Session(bind=database, join_transaction_mode="create_savepoint") as session:
        user = session.scalars(select(User).where(User.login == credentials["login"])).one()
        assert user.created_at is not None
        assert user.clearance == "internal"
        assert user.password_hash.startswith("$argon2id$")
        assert password_hasher.verify(user.password_hash, credentials["password"])


def test_duplicate_login_returns_conflict(client, database, credentials):
    assert client.post("/api/register", json=credentials).status_code == 201

    result = client.post("/api/register", json=credentials)

    assert result.status_code == 409
    assert result.json()["detail"] == "Этот логин уже занят."
    with Session(bind=database, join_transaction_mode="create_savepoint") as session:
        assert session.scalars(select(User.id).where(User.login == credentials["login"])).one()


def test_weak_password_returns_safe_validation_message(client, database, credentials):
    weak_password = "weakpass"
    result = client.post("/api/register", json={**credentials, "password": weak_password})

    assert result.status_code == 422
    assert "специальный символ" in result.json()["detail"]
    assert weak_password not in result.text
    with Session(bind=database, join_transaction_mode="create_savepoint") as session:
        assert session.scalar(select(User.id).where(User.login == credentials["login"])) is None


def test_user_can_read_resource_at_own_clearance(client, credentials):
    assert client.get("/api/resources").status_code == 401
    assert client.post("/api/register", json=credentials).status_code == 201
    catalog = client.get("/api/resources").json()
    resource = next(item for item in catalog["resources"] if item["classification"] == "internal")

    result = client.get(f"/api/resources/{resource['id']}")

    assert resource["allowed"] is True
    assert result.status_code == 200
    assert result.json()["content"]


def test_user_cannot_read_resource_above_clearance(client, credentials):
    assert client.post("/api/register", json=credentials).status_code == 201
    catalog = client.get("/api/resources").json()
    resource = next(item for item in catalog["resources"] if item["classification"] == "confidential")

    result = client.get(f"/api/resources/{resource['id']}")

    assert resource["allowed"] is False
    assert "content" not in resource
    assert result.status_code == 403
    assert result.json().keys() == {"detail"}
    assert "confidential" in result.json()["detail"]
