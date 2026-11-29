import pytest

from studio_db.routes import create_app


@pytest.fixture
def app():
    return create_app()  # fresh empty in-memory store per test


@pytest.fixture
def client(app):
    return app.test_client()
