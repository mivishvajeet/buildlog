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
    password = "a-long-test-password"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "display_name": "Buildlog Tester", "password": password},
    )
    assert registered.status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_project(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/projects", headers=headers, json={"name": "Buildlog API"})
    assert response.status_code == 201
    return response.json()["id"]


def test_milestone_crud_and_project_ownership(client: TestClient) -> None:
    owner_headers = auth(register_and_login(client, "milestone-owner@example.com"))
    other_headers = auth(register_and_login(client, "milestone-other@example.com"))
    project_id = create_project(client, owner_headers)
    base = f"/api/v1/projects/{project_id}/milestones"

    created = client.post(
        base,
        headers=owner_headers,
        json={
            "title": "API foundation",
            "description": "Build core endpoints",
            "weight": "2.50",
            "due_date": "2027-01-15",
        },
    )
    assert created.status_code == 201
    milestone = created.json()
    milestone_id = milestone["id"]
    assert milestone["status"] == "planned"
    assert milestone["weight"] == "2.50"

    listed = client.get(base, headers=owner_headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = client.patch(
        f"{base}/{milestone_id}",
        headers=owner_headers,
        json={"status": "completed"},
    )
    assert updated.status_code == 200
    assert updated.json()["completed_at"] is not None

    assert client.get(base, headers=other_headers).status_code == 404
    assert client.get(f"{base}/{milestone_id}", headers=other_headers).status_code == 404

    deleted = client.delete(f"{base}/{milestone_id}", headers=owner_headers)
    assert deleted.status_code == 204
    assert client.get(f"{base}/{milestone_id}", headers=owner_headers).status_code == 404


def test_task_crud_filters_and_milestone_validation(client: TestClient) -> None:
    headers = auth(register_and_login(client, "task-owner@example.com"))
    project_id = create_project(client, headers)
    base = f"/api/v1/projects/{project_id}"
    milestone_response = client.post(
        f"{base}/milestones",
        headers=headers,
        json={"title": "First milestone"},
    )
    assert milestone_response.status_code == 201
    milestone_id = milestone_response.json()["id"]

    created = client.post(
        f"{base}/tasks",
        headers=headers,
        json={
            "title": "Implement task endpoints",
            "priority": "high",
            "milestone_id": milestone_id,
            "due_date": "2027-01-10",
        },
    )
    assert created.status_code == 201
    task_id = created.json()["id"]
    assert created.json()["status"] == "todo"
    assert created.json()["milestone_id"] == milestone_id

    done = client.patch(
        f"{base}/tasks/{task_id}",
        headers=headers,
        json={"status": "done"},
    )
    assert done.status_code == 200
    assert done.json()["completed_at"] is not None

    filtered = client.get(f"{base}/tasks?status=done", headers=headers)
    assert filtered.status_code == 200
    assert [task["id"] for task in filtered.json()] == [task_id]

    unassigned_filter = client.get(
        f"{base}/tasks?milestone_id=00000000-0000-0000-0000-000000000000",
        headers=headers,
    )
    assert unassigned_filter.status_code == 200
    assert unassigned_filter.json() == []

    invalid_milestone = client.post(
        f"{base}/tasks",
        headers=headers,
        json={
            "title": "Wrong milestone",
            "milestone_id": "00000000-0000-0000-0000-000000000000",
        },
    )
    assert invalid_milestone.status_code == 422

    assert client.delete(f"{base}/tasks/{task_id}", headers=headers).status_code == 204
    assert client.get(f"{base}/tasks/{task_id}", headers=headers).status_code == 404


def test_milestone_and_task_endpoints_require_authentication(client: TestClient) -> None:
    project_headers = auth(register_and_login(client, "auth-check@example.com"))
    project_id = create_project(client, project_headers)
    assert client.get(f"/api/v1/projects/{project_id}/milestones").status_code == 401
    assert client.get(f"/api/v1/projects/{project_id}/tasks").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "   "},
        {"title": "Invalid status", "status": "started"},
        {"title": "Invalid weight", "weight": 0},
    ],
)
def test_milestone_payload_validation(client: TestClient, payload: dict) -> None:
    headers = auth(register_and_login(client, "milestone-validation@example.com"))
    project_id = create_project(client, headers)
    response = client.post(
        f"/api/v1/projects/{project_id}/milestones",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 422
