"""Schemas for user and role administration."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.enums import UserStatus


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=256)
    email: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=128)
    employee_id: str | None = Field(default=None, max_length=64)
    role_ids: list[int] = Field(default_factory=list)
    storage_quota_bytes: int | None = Field(default=None, ge=0)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    email: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=128)
    employee_id: str | None = Field(default=None, max_length=64)
    status: UserStatus | None = None
    role_ids: list[int] | None = None
    storage_quota_bytes: int | None = Field(default=None, ge=0)


class AdminPasswordReset(BaseModel):
    new_password: str = Field(min_length=8, max_length=256)


class RoleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=256)
    color: str = Field(default="#5865F2", pattern=r"^#[0-9a-fA-F]{6}$")
    rank: int = Field(default=0, ge=0, le=1000)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=256)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    rank: int | None = Field(default=None, ge=0, le=1000)
    permissions: list[str] | None = None


class PermissionInfo(BaseModel):
    """A single assignable permission, for the role editor UI."""

    key: str
    label: str
    group: str
