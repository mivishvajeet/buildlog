from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MilestoneStatus = Literal["planned", "in_progress", "completed", "cancelled"]


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    weight: Decimal = Field(default=Decimal("1.00"), gt=0, max_digits=8, decimal_places=2)
    status: MilestoneStatus = "planned"
    due_date: date | None = None
    sort_order: int = Field(default=0, ge=0)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Milestone title cannot be blank")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class MilestoneUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    description: str | None = Field(default=None, max_length=10000)
    weight: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)
    status: MilestoneStatus | None = None
    due_date: date | None = None
    sort_order: int | None = Field(default=None, ge=0)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Milestone title cannot be blank")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class MilestoneRead(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    description: str | None
    weight: Decimal
    status: MilestoneStatus
    due_date: date | None
    completed_at: datetime | None
    sort_order: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
