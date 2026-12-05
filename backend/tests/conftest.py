from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

import auth
import database
import main
import organiser

@pytest.fixture
def client(monkeypatch):
    test_url = database.engine.url.set(database="booksure_test")

    if test_url.database != "booksure_test":
        raise RuntimeError("Tests must use booksure_test")

    admin_engine = create_engine(
        test_url,
        connect_args={"connect_timeout": 5},
    )

    schema_name = f"test_{uuid4().hex}"
    test_engine = None
    schema_created = False

    try:
        with admin_engine.begin() as connection:
            actual_database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

            if actual_database != "booksure_test":
                raise RuntimeError(
                    "Refusing to modify a non-test database"
                )

            connection.execute(
                text(f'CREATE SCHEMA "{schema_name}"')
            )
            schema_created = True

        test_engine = create_engine(
            test_url,
            pool_pre_ping=True,
            connect_args={
                "connect_timeout": 5,
                "options": f"-csearch_path={schema_name}",
            },
        )

        schema_sql = (
            Path(__file__).parent / "schema.sql"
        ).read_text(encoding="utf-8")

        with test_engine.begin() as connection:
            for statement in schema_sql.split(";"):
                if statement.strip():
                    connection.execute(text(statement))

        # Replace every imported application engine with the test engine.
        monkeypatch.setattr(database, "engine", test_engine)
        monkeypatch.setattr(auth, "engine", test_engine)
        monkeypatch.setattr(main, "engine", test_engine)
        monkeypatch.setattr(organiser, "engine", test_engine)


        with TestClient(main.app) as test_client:
            yield test_client

    finally:
        if test_engine is not None:
            test_engine.dispose()

        if schema_created:
            with admin_engine.begin() as connection:
                connection.execute(
                    text(f'DROP SCHEMA "{schema_name}" CASCADE')
                )

        admin_engine.dispose()


@pytest.fixture
def account(client):
    def create_account(email):
        password = "BookSure-test-password!"

        response = client.post(
            "/auth/register",
            json={
                "full_name": "Test Customer",
                "email": email,
                "password": password,
            },
        )

        assert response.status_code == 201, response.text
        assert "password" not in response.json()
        assert "password_hash" not in response.json()

        login = client.post(
            "/auth/login",
            json={
                "email": email,
                "password": password,
            },
        )

        assert login.status_code == 200, login.text

        return {
            "Authorization": (
                f"Bearer {login.json()['access_token']}"
            )
        }

    return create_account