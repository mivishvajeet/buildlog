from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RepositoryVisibility = Literal["private", "public", "internal"]


class RepositoryCreate(BaseModel):
    github_repository_id: int = Field(gt=0)
    owner_login: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    default_branch: str | None = Field(default=None, max_length=255)
    visibility: RepositoryVisibility = "private"
    is_archived: bool = False
    html_url: str = Field(min_length=1, max_length=500)

    @field_validator("owner_login", "name")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Repository owner and name cannot be blank")
        return value

    @field_validator("default_branch")
    @classmethod
    def normalize_branch(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("html_url")
    @classmethod
    def validate_github_url(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith("https://github.com/"):
            raise ValueError("Repository URL must be an HTTPS GitHub URL")
        return value.rstrip("/")

    @model_validator(mode="after")
    def validate_repository_url_matches_name(self):
        expected_url = f"https://github.com/{self.owner_login}/{self.name}"
        if self.html_url != expected_url:
            raise ValueError("Repository URL must match the supplied owner and repository name")
        return self


class RepositoryUpdate(BaseModel):
    default_branch: str | None = Field(default=None, max_length=255)
    visibility: RepositoryVisibility | None = None
    is_archived: bool | None = None

    @field_validator("default_branch")
    @classmethod
    def normalize_branch(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class RepositoryRead(BaseModel):
    id: UUID
    github_repository_id: int
    owner_login: str
    name: str
    full_name: str
    default_branch: str | None
    visibility: RepositoryVisibility
    is_archived: bool
    html_url: str
    last_synced_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectRepositoryCreate(BaseModel):
    repository_id: UUID
    is_primary: bool = False


class ProjectRepositoryUpdate(BaseModel):
    is_primary: bool


class ProjectRepositoryRead(BaseModel):
    project_id: UUID
    repository_id: UUID
    is_primary: bool
    repository: RepositoryRead

    model_config = ConfigDict(from_attributes=True)
