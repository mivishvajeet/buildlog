from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.database import get_db
from app.models.milestone import Milestone
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.schemas.tasks import TaskCreate, TaskRead, TaskUpdate

router = APIRouter(prefix="/projects/{project_id}/tasks", tags=["tasks"])


def _get_owned_project(project_id: UUID, user_id: UUID, db: Session) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.user_id == user_id)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_task(project_id: UUID, task_id: UUID, db: Session) -> Task:
    task = db.scalar(
        select(Task).where(Task.id == task_id, Task.project_id == project_id)
    )
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def _validate_milestone(
    project_id: UUID, milestone_id: UUID | None, db: Session
) -> None:
    if milestone_id is None:
        return
    milestone = db.scalar(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    if milestone is None:
        raise HTTPException(
            status_code=422,
            detail="Milestone must belong to the selected project",
        )


@router.post("", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: UUID,
    payload: TaskCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Task:
    _get_owned_project(project_id, current_user.id, db)
    _validate_milestone(project_id, payload.milestone_id, db)
    task = Task(
        project_id=project_id,
        milestone_id=payload.milestone_id,
        title=payload.title,
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        due_date=payload.due_date,
        completed_at=datetime.now(UTC) if payload.status == "done" else None,
    )
    db.add(task)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Task could not be created") from exc
    db.refresh(task)
    return task


@router.get("", response_model=list[TaskRead])
def list_tasks(
    project_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    status_filter: str | None = Query(default=None, alias="status"),
    milestone_id: UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Task]:
    _get_owned_project(project_id, current_user.id, db)
    statement = select(Task).where(Task.project_id == project_id)
    if status_filter is not None:
        if status_filter not in {"todo", "in_progress", "blocked", "done", "cancelled"}:
            raise HTTPException(status_code=422, detail="Invalid task status")
        statement = statement.where(Task.status == status_filter)
    if milestone_id is not None:
        statement = statement.where(Task.milestone_id == milestone_id)
    statement = (
        statement.order_by(Task.due_date.is_(None), Task.due_date, Task.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement).all())


@router.get("/{task_id}", response_model=TaskRead)
def get_task(
    project_id: UUID,
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Task:
    _get_owned_project(project_id, current_user.id, db)
    return _get_task(project_id, task_id, db)


@router.patch("/{task_id}", response_model=TaskRead)
def update_task(
    project_id: UUID,
    task_id: UUID,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Task:
    _get_owned_project(project_id, current_user.id, db)
    task = _get_task(project_id, task_id, db)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one task field is required")
    if "milestone_id" in changes:
        _validate_milestone(project_id, changes["milestone_id"], db)
    for field, value in changes.items():
        if field in {"title", "status", "priority"} and value is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(task, field, value)
    if "status" in changes:
        if task.status == "done" and task.completed_at is None:
            task.completed_at = datetime.now(UTC)
        elif task.status != "done":
            task.completed_at = None
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Task update conflicts with stored data"
        ) from exc
    db.refresh(task)
    return task


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    project_id: UUID,
    task_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    _get_owned_project(project_id, current_user.id, db)
    task = _get_task(project_id, task_id, db)
    db.delete(task)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
