from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db
from app.main import app
from app.models import Base

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture
def client():
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "display_name": "Repository Tester",
            "password": "a-long-test-password",
        },
    )
    assert response.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "a-long-test-password"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_project(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "Buildlog Repository Test"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def create_repository(client: TestClient, headers: dict[str, str], repo_id: int = 123456) -> dict:
    response = client.post(
        "/api/v1/repositories",
        headers=headers,
        json={
            "github_repository_id": repo_id,
            "owner_login": "mivishvajeet",
            "name": f"sample-{repo_id}",
            "default_branch": "main",
            "visibility": "private",
            "html_url": f"https://github.com/mivishvajeet/sample-{repo_id}",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_repository_crud_and_owner_isolation(client: TestClient) -> None:
    owner = auth(register_and_login(client, "repo-owner@example.com"))
    other = auth(register_and_login(client, "repo-other@example.com"))

    created = create_repository(client, owner)
    assert created["full_name"] == "mivishvajeet/sample-123456"

    listed = client.get("/api/v1/repositories", headers=owner)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    assert client.get(
        f"/api/v1/repositories/{created['id']}", headers=other
    ).status_code == 404
    assert client.get("/api/v1/repositories", headers=other).json() == []

    updated = client.patch(
        f"/api/v1/repositories/{created['id']}",
        headers=owner,
        json={"default_branch": "develop", "is_archived": True},
    )
    assert updated.status_code == 200
    assert updated.json()["default_branch"] == "develop"
    assert updated.json()["is_archived"] is True

    assert client.delete(
        f"/api/v1/repositories/{created['id']}", headers=owner
    ).status_code == 204
    assert client.get(
        f"/api/v1/repositories/{created['id']}", headers=owner
    ).status_code == 404


def test_project_repository_linking_and_primary_selection(client: TestClient) -> None:
    headers = auth(register_and_login(client, "repo-link@example.com"))
    project_id = create_project(client, headers)
    first = create_repository(client, headers, 100001)
    second = create_repository(client, headers, 100002)

    linked_first = client.post(
        f"/api/v1/projects/{project_id}/repositories",
        headers=headers,
        json={"repository_id": first["id"], "is_primary": True},
    )
    assert linked_first.status_code == 201
    assert linked_first.json()["is_primary"] is True

    linked_second = client.post(
        f"/api/v1/projects/{project_id}/repositories",
        headers=headers,
        json={"repository_id": second["id"], "is_primary": False},
    )
    assert linked_second.status_code == 201

    selected = client.patch(
        f"/api/v1/projects/{project_id}/repositories/{second['id']}",
        headers=headers,
        json={"is_primary": True},
    )
    assert selected.status_code == 200
    assert selected.json()["is_primary"] is True

    links = client.get(
        f"/api/v1/projects/{project_id}/repositories", headers=headers
    )
    assert links.status_code == 200
    assert len(links.json()) == 2
    primary = [item for item in links.json() if item["is_primary"]]
    assert len(primary) == 1
    assert primary[0]["repository"]["id"] == second["id"]

    assert client.delete(
        f"/api/v1/projects/{project_id}/repositories/{second['id']}",
        headers=headers,
    ).status_code == 204


def test_cannot_link_another_users_repository(client: TestClient) -> None:
    owner = auth(register_and_login(client, "repo-link-owner@example.com"))
    other = auth(register_and_login(client, "repo-link-other@example.com"))
    project_id = create_project(client, owner)
    repository = create_repository(client, other, 200001)

    response = client.post(
        f"/api/v1/projects/{project_id}/repositories",
        headers=owner,
        json={"repository_id": repository["id"]},
    )
    assert response.status_code == 404


def test_repository_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get("/api/v1/repositories").status_code == 401
    assert client.post(
        "/api/v1/repositories",
        json={
            "github_repository_id": 300001,
            "owner_login": "owner",
            "name": "private-repo",
            "html_url": "https://github.com/owner/private-repo",
        },
    ).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {
            "github_repository_id": 0,
            "owner_login": "owner",
            "name": "repo",
            "html_url": "https://github.com/owner/repo",
        },
        {
            "github_repository_id": 300002,
            "owner_login": " ",
            "name": "repo",
            "html_url": "https://github.com/owner/repo",
        },
        {
            "github_repository_id": 300003,
            "owner_login": "owner",
            "name": "repo",
            "html_url": "http://github.com/owner/repo",
        },
        {
            "github_repository_id": 300004,
            "owner_login": "owner",
            "name": "repo",
            "visibility": "secret",
            "html_url": "https://github.com/owner/repo",
        },
        {
            "github_repository_id": 300005,
            "owner_login": "owner",
            "name": "repo",
            "html_url": "https://github.com/another-owner/repo",
        },
    ],
)
def test_repository_payload_validation(client: TestClient, payload: dict) -> None:
    headers = auth(register_and_login(client, f"validation-{uuid4()}@example.com"))
    response = client.post("/api/v1/repositories", headers=headers, json=payload)
    assert response.status_code == 422
