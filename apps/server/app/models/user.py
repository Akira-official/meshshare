"""User, Role and Session models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.columns import enum_column
from app.models.enums import Permission, UserStatus
from app.models.mixins import TimestampMixin

# Many-to-many: a user can hold several roles (Discord-style). Effective permissions are the
# union of all the user's roles' permissions.
user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
)


class Role(Base, TimestampMixin):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    # Hex color for the Discord-like role chip in the UI.
    color: Mapped[str] = mapped_column(String(9), default="#5865F2", nullable=False)
    # Higher rank = more authority; used for role-hierarchy checks (who can manage whom).
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False, index=True)
    # System roles (Owner, Administrator, ...) ship by default and cannot be deleted.
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Combined Permission bitmask stored as an integer.
    permissions_bits: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    members: Mapped[list[User]] = relationship(
        secondary=user_roles,
        back_populates="roles",
    )

    @property
    def permissions(self) -> Permission:
        return Permission(self.permissions_bits)

    @permissions.setter
    def permissions(self, value: Permission) -> None:
        self.permissions_bits = int(value)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    avatar_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    department: Mapped[str | None] = mapped_column(String(128), nullable=True)
    employee_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    status: Mapped[UserStatus] = mapped_column(
        enum_column(UserStatus, length=16), default=UserStatus.ACTIVE, nullable=False
    )
    # Per-user storage quota in bytes; NULL = unlimited (governed by role/global policy).
    storage_quota_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_used_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # ── Two-factor authentication (TOTP / Google Authenticator) ───────────────
    # The base32 secret is set at enrollment; 2FA is only enforced once enabled. Recovery codes
    # are stored as SHA-256 hashes (one-time use) so a lost device doesn't mean lockout.
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    totp_recovery_codes: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    roles: Mapped[list[Role]] = relationship(
        secondary=user_roles,
        back_populates="members",
        lazy="selectin",
    )
    sessions: Mapped[list[Session]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )

    @property
    def effective_permissions(self) -> Permission:
        """Union of all role permissions. ADMINISTRATOR implies everything."""
        result = Permission.NONE
        for role in self.roles:
            result |= role.permissions
        if Permission.ADMINISTRATOR in result:
            return Permission.all()
        return result

    def has_permission(self, permission: Permission) -> bool:
        perms = self.effective_permissions
        return Permission.ADMINISTRATOR in perms or permission in perms

    @property
    def is_active(self) -> bool:
        return self.status == UserStatus.ACTIVE

    @property
    def two_factor_enabled(self) -> bool:
        return bool(self.totp_enabled)


class Session(Base, TimestampMixin):
    """A refresh-token-backed login session. Enables multi-session, expiry and revocation."""

    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("refresh_token_hash", name="uq_sessions_refresh"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Only the hash of the opaque refresh token is stored, never the token itself.
    refresh_token_hash: Mapped[str] = mapped_column(String(128), nullable=False)

    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)

    remember_me: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")

    @property
    def is_active(self) -> bool:
        from app.core.time import as_aware_utc, utcnow

        if self.revoked_at is not None:
            return False
        return as_aware_utc(self.expires_at) > utcnow()
