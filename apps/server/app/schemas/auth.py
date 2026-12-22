"""Pydantic schemas for authentication and the current-user profile."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import permission_names
from app.models.user import Role, Session, User


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    remember_me: bool = False
    # 6-digit TOTP code or a recovery code, required only when the account has 2FA enabled.
    totp_code: str | None = Field(default=None, max_length=32)


class MfaChallenge(BaseModel):
    """Returned by /login when the password is correct but a 2FA code is still required."""

    mfa_required: bool = True


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class TwoFactorSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TwoFactorEnableRequest(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class TwoFactorEnableResponse(BaseModel):
    recovery_codes: list[str]


class TwoFactorDisableRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class MessageResponse(BaseModel):
    message: str


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    color: str
    rank: int
    is_system: bool
    permissions: list[str]

    @classmethod
    def from_role(cls, role: Role) -> RoleOut:
        return cls(
            id=role.id,
            name=role.name,
            description=role.description,
            color=role.color,
            rank=role.rank,
            is_system=role.is_system,
            permissions=permission_names(role.permissions),
        )


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    email: str | None
    avatar_path: str | None
    department: str | None
    employee_id: str | None
    status: str
    storage_quota_bytes: int | None
    storage_used_bytes: int
    last_login_at: datetime | None
    created_at: datetime
    roles: list[RoleOut]
    # Flattened effective permissions across all roles, for the UI to gate features.
    permissions: list[str]
    two_factor_enabled: bool

    @classmethod
    def from_user(cls, user: User, *, storage_used: int = 0) -> UserOut:
        return cls(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            email=user.email,
            avatar_path=user.avatar_path,
            department=user.department,
            employee_id=user.employee_id,
            status=user.status.value,
            storage_quota_bytes=user.storage_quota_bytes,
            storage_used_bytes=storage_used,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            roles=[RoleOut.from_role(role) for role in user.roles],
            permissions=permission_names(user.effective_permissions),
            two_factor_enabled=user.two_factor_enabled,
        )


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_agent: str | None
    ip_address: str | None
    remember_me: bool
    created_at: datetime
    last_seen_at: datetime | None
    expires_at: datetime
    current: bool = False

    @classmethod
    def from_session(cls, session: Session, *, current: bool) -> SessionOut:
        return cls(
            id=session.id,
            user_agent=session.user_agent,
            ip_address=session.ip_address,
            remember_me=session.remember_me,
            created_at=session.created_at,
            last_seen_at=session.last_seen_at,
            expires_at=session.expires_at,
            current=current,
        )
