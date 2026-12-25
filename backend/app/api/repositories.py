from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.auth import get_current_user
from app.core.database import get_db
from app.models.project import Project
from app.models.project_repository import ProjectRepository
from app.models.repository import Repository
from app.models.user import User
from app.schemas.repositories import (
    ProjectRepositoryCreate,
    ProjectRepositoryRead,
    ProjectRepositoryUpdate,
    RepositoryCreate,
    RepositoryRead,
    RepositoryUpdate,
)

router = APIRouter(tags=["repositories"])


def _get_owned_project(project_id: UUID, user_id: UUID, db: Session) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.user_id == user_id)
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_owned_repository(
    repository_id: UUID, user_id: UUID, db: Session
) -> Repository:
    repository = db.scalar(
        select(Repository).where(
            Repository.id == repository_id,
            Repository.user_id == user_id,
        )
    )
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository not found")
    return repository


@router.post(
    "/repositories",
    response_model=RepositoryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_repository(
    payload: RepositoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Repository:
    repository = Repository(
        user_id=current_user.id,
        github_repository_id=payload.github_repository_id,
        owner_login=payload.owner_login,
        name=payload.name,
        full_name=f"{payload.owner_login}/{payload.name}",
        default_branch=payload.default_branch,
        visibility=payload.visibility,
        is_archived=payload.is_archived,
        html_url=payload.html_url,
    )
    db.add(repository)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This GitHub repository is already registered",
        ) from exc
    db.refresh(repository)
    return repository


@router.get("/repositories", response_model=list[RepositoryRead])
def list_repositories(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Repository]:
    statement = (
        select(Repository)
        .where(Repository.user_id == current_user.id)
        .order_by(Repository.full_name)
        .offset(offset)
        .limit(limit)
    )
    return list(db.scalars(statement).all())


@router.get("/repositories/{repository_id}", response_model=RepositoryRead)
def get_repository(
    repository_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Repository:
    return _get_owned_repository(repository_id, current_user.id, db)


@router.patch("/repositories/{repository_id}", response_model=RepositoryRead)
def update_repository(
    repository_id: UUID,
    payload: RepositoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Repository:
    repository = _get_owned_repository(repository_id, current_user.id, db)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="At least one repository field is required")
    for field, value in changes.items():
        if field in {"visibility", "is_archived"} and value is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
        setattr(repository, field, value)
    db.commit()
    db.refresh(repository)
    return repository


@router.delete("/repositories/{repository_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(
    repository_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    repository = _get_owned_repository(repository_id, current_user.id, db)
    db.delete(repository)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/projects/{project_id}/repositories",
    response_model=ProjectRepositoryRead,
    status_code=status.HTTP_201_CREATED,
)
def link_repository(
    project_id: UUID,
    payload: ProjectRepositoryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProjectRepository:
    _get_owned_project(project_id, current_user.id, db)
    _get_owned_repository(payload.repository_id, current_user.id, db)
    existing = db.get(ProjectRepository, (project_id, payload.repository_id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="Repository is already linked to this project")
    if payload.is_primary:
        db.execute(
            update(ProjectRepository)
            .where(ProjectRepository.project_id == project_id)
            .values(is_primary=False)
        )
    link = ProjectRepository(
        project_id=project_id,
        repository_id=payload.repository_id,
        is_primary=payload.is_primary,
    )
    db.add(link)
    db.commit()
    return db.scalar(
        select(ProjectRepository)
        .options(selectinload(ProjectRepository.repository))
        .where(
            ProjectRepository.project_id == project_id,
            ProjectRepository.repository_id == payload.repository_id,
        )
    )


@router.get(
    "/projects/{project_id}/repositories",
    response_model=list[ProjectRepositoryRead],
)
def list_project_repositories(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ProjectRepository]:
    _get_owned_project(project_id, current_user.id, db)
    statement = (
        select(ProjectRepository)
        .join(ProjectRepository.repository)
        .options(selectinload(ProjectRepository.repository))
        .where(
            ProjectRepository.project_id == project_id,
            Repository.user_id == current_user.id,
        )
        .order_by(ProjectRepository.is_primary.desc(), Repository.full_name)
    )
    return list(db.scalars(statement).all())


@router.patch(
    "/projects/{project_id}/repositories/{repository_id}",
    response_model=ProjectRepositoryRead,
)
def update_project_repository(
    project_id: UUID,
    repository_id: UUID,
    payload: ProjectRepositoryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ProjectRepository:
    _get_owned_project(project_id, current_user.id, db)
    _get_owned_repository(repository_id, current_user.id, db)
    link = db.get(ProjectRepository, (project_id, repository_id))
    if link is None:
        raise HTTPException(status_code=404, detail="Repository link not found")
    if payload.is_primary:
        db.execute(
            update(ProjectRepository)
            .where(ProjectRepository.project_id == project_id)
            .values(is_primary=False)
        )
        link.is_primary = True
    else:
        link.is_primary = False
    db.commit()
    return db.scalar(
        select(ProjectRepository)
        .options(selectinload(ProjectRepository.repository))
        .where(
            ProjectRepository.project_id == project_id,
            ProjectRepository.repository_id == repository_id,
        )
    )


@router.delete(
    "/projects/{project_id}/repositories/{repository_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unlink_repository(
    project_id: UUID,
    repository_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    _get_owned_project(project_id, current_user.id, db)
    _get_owned_repository(repository_id, current_user.id, db)
    link = db.get(ProjectRepository, (project_id, repository_id))
    if link is None:
        raise HTTPException(status_code=404, detail="Repository link not found")
    db.delete(link)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
