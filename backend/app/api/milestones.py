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
from app.models.user import User
from app.schemas.milestones import MilestoneCreate, MilestoneRead, MilestoneUpdate

router = APIRouter(prefix="/projects/{project_id}/milestones", tags=["milestones"])


def _get_owned_project(project_id: UUID, user_id: UUID, db: Session) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.user_id == user_id)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_milestone(project_id: UUID, milestone_id: UUID, db: Session) -> Milestone:
    milestone = db.scalar(
        select(Milestone).where(
            Milestone.id == milestone_id,
            Milestone.project_id == project_id,
        )
    )
    if milestone is None:
        raise HTTPException(status_code=404, detail="Milestone not found")
    return milestone


@router.post("", response_model=MilestoneRead, status_code=status.HTTP_201_CREATED)
def create_milestone(
    project_id: UUID,
    payload: MilestoneCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Milestone:
    _get_owned_project(project_id, current_user.id, db)
    milestone = Milestone(
        project_id=project_id,
        title=payload.title,
        description=payload.description,
        weight=payload.weight,
        status=payload.status,
        due_date=payload.due_date,
        sort_order=payload.sort_order,
        completed_at=datetime.now(UTC) if payload.status == "completed" else None,
    )
    db.add(milestone)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Milestone could not be created") from exc
    db.refresh(milestone)
    return milestone


@router.get("", response_model=list[MilestoneRead])
def list_milestones(
    project_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Milestone]:
    _get_owned_project(project_id, current_user.id, db)
    statement = (
        select(Milestone)
        .where(Milestone.project_id == project_id)
        .order_by(Milestone.sort_order, Milestone.created_at)
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement).all())


@router.get("/{milestone_id}", response_model=MilestoneRead)
def get_milestone(
    project_id: UUID,
    milestone_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Milestone:
    _get_owned_project(project_id, current_user.id, db)
    return _get_milestone(project_id, milestone_id, db)


@router.patch("/{milestone_id}", response_model=MilestoneRead)
def update_milestone(
    project_id: UUID,
    milestone_id: UUID,
    payload: MilestoneUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Milestone:
    _get_owned_project(project_id, current_user.id, db)
    milestone = _get_milestone(project_id, milestone_id, db)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one milestone field is required")
    for field, value in changes.items():
        if field in {"title", "weight", "status"} and value is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(milestone, field, value)
    if "status" in changes:
        if milestone.status == "completed" and milestone.completed_at is None:
            milestone.completed_at = datetime.now(UTC)
        elif milestone.status != "completed":
            milestone.completed_at = None
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Milestone update conflicts with stored data"
        ) from exc
    db.refresh(milestone)
    return milestone


@router.delete("/{milestone_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_milestone(
    project_id: UUID,
    milestone_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    _get_owned_project(project_id, current_user.id, db)
    milestone = _get_milestone(project_id, milestone_id, db)
    db.delete(milestone)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
