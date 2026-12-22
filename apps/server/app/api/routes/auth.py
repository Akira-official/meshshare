"""Authentication endpoints: login, refresh, logout, current user, password change, sessions."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.cookies import clear_auth_cookies, set_auth_cookies, set_device_cookie
from app.api.deps import CurrentUser, DbSession
from app.core.config import get_settings
from app.core.net import client_ip
from app.core.ratelimit import login_rate_limiter
from app.core.security import (
    create_access_token,
    generate_recovery_codes,
    generate_totp_secret,
    hash_password,
    hash_recovery_code,
    hash_token,
    totp_provisioning_uri,
    verify_password,
    verify_totp,
)
from app.models.enums import LogCategory, LogStatus, Permission
from app.models.user import Session as SessionModel
from app.models.user import User
from app.schemas.auth import (
    LoginRequest,
    MessageResponse,
    MfaChallenge,
    PasswordChangeRequest,
    SessionOut,
    TwoFactorDisableRequest,
    TwoFactorEnableRequest,
    TwoFactorEnableResponse,
    TwoFactorSetupResponse,
    UserOut,
)
from app.services import audit, auth_service, device_service
from app.services.notifications import hub

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(
    response: Response, *, user_id: int, refresh_token: str, remember_me: bool
) -> None:
    access_token = create_access_token(user_id)
    set_auth_cookies(
        response,
        access_token=access_token,
        refresh_token=refresh_token,
        remember_me=remember_me,
    )


def _consume_recovery_code(user: User, code: str) -> bool:
    """One-time use: if the code matches a stored recovery hash, spend it and return True."""
    codes = user.totp_recovery_codes or []
    hashed = hash_recovery_code(code)
    if hashed in codes:
        user.totp_recovery_codes = [c for c in codes if c != hashed]
        return True
    return False


@router.post("/login", response_model=None)
def login(
    payload: LoginRequest, request: Request, response: Response, db: DbSession
) -> UserOut | MfaChallenge:
    ip = client_ip(request)
    throttle_key = f"{ip}:{payload.username.lower()}"

    retry_after = login_rate_limiter.retry_after(throttle_key)
    if retry_after > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    user = auth_service.authenticate(db, payload.username, payload.password)
    if user is None:
        login_rate_limiter.register_failure(throttle_key)
        audit.record(
            db,
            category=LogCategory.AUTH,
            action="login",
            status=LogStatus.DENIED,
            request=request,
            message=f"Failed login for '{payload.username}'",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password"
        )

    # ── Two-factor gate ─────────────────────────────────────────────────────────
    # If the account has 2FA on, the password alone isn't enough — a valid TOTP (or recovery)
    # code is required. A missing code is a *challenge* (not a failure); a wrong code counts.
    if user.two_factor_enabled:
        if not payload.totp_code:
            return MfaChallenge()
        if not (
            verify_totp(user.totp_secret or "", payload.totp_code)
            or _consume_recovery_code(user, payload.totp_code)
        ):
            login_rate_limiter.register_failure(throttle_key)
            audit.record(
                db,
                category=LogCategory.AUTH,
                action="login",
                status=LogStatus.DENIED,
                user_id=user.id,
                request=request,
                message=f"Invalid 2FA code for {user.username}",
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication code",
                headers={"X-MeshShare-MFA": "invalid"},
            )

    login_rate_limiter.reset(throttle_key)

    # ── Device authorization gate ──────────────────────────────────────────────
    # Valid credentials are not enough: the device must be approved by an admin (loopback /
    # the server host is trusted automatically). This keeps unknown machines off the network.
    settings = get_settings()
    device_id = request.cookies.get(settings.device_cookie_name) or device_service.new_device_id()
    decision = device_service.resolve_for_login(
        db, device_id=device_id, ip=ip, user_agent=request.headers.get("user-agent"), user=user
    )
    if not decision.allowed:
        audit.record(
            db,
            category=LogCategory.SECURITY,
            action="device_denied",
            status=LogStatus.DENIED,
            user_id=user.id,
            target_type="device",
            target_id=decision.device.id,
            request=request,
            message=f"Login from {decision.reason} device blocked ({user.username})",
        )
        db.commit()
        if decision.reason == "pending":
            # Live-alert admins so they can approve the new device without watching the list.
            hub.push(
                "device_pending",
                title="Device awaiting approval",
                message=f"“{decision.device.name}” ({ip}) is trying to sign in as {user.username}.",
                level="warning",
                require_permission=Permission.MANAGE_DEVICES,
                data={"device_id": decision.device.id},
            )
        # The device cookie must persist even on denial, so the client keeps a stable identity
        # for the pending-approval poll and future logins. HTTPException drops the injected
        # response, so carry the Set-Cookie header explicitly.
        carrier = Response()
        set_device_cookie(carrier, device_id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This device is blocked."
                if decision.reason == "blocked"
                else "This device is awaiting administrator approval."
            ),
            headers={
                "X-MeshShare-Device": decision.reason,
                "set-cookie": carrier.headers["set-cookie"],
            },
        )

    set_device_cookie(response, device_id)
    session, raw_refresh = auth_service.create_session(
        db,
        user,
        remember_me=payload.remember_me,
        user_agent=request.headers.get("user-agent"),
        ip_address=ip,
    )
    _issue_tokens(
        response, user_id=user.id, refresh_token=raw_refresh, remember_me=payload.remember_me
    )

    audit.record(
        db,
        category=LogCategory.AUTH,
        action="login",
        status=LogStatus.SUCCESS,
        user_id=user.id,
        target_type="device",
        target_id=decision.device.id,
        request=request,
        message=f"{user.username} logged in",
    )
    db.commit()
    return UserOut.from_user(user)


@router.post("/refresh", response_model=UserOut)
def refresh(request: Request, response: Response, db: DbSession) -> UserOut:
    settings = get_settings()
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if not raw_refresh:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No refresh token")

    result = auth_service.rotate_session(db, raw_refresh, ip_address=client_ip(request))
    if result is None:
        clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid"
        )

    session, new_refresh, user = result
    _issue_tokens(
        response, user_id=user.id, refresh_token=new_refresh, remember_me=session.remember_me
    )
    db.commit()
    return UserOut.from_user(user)


@router.post("/logout", response_model=MessageResponse)
def logout(request: Request, response: Response, db: DbSession) -> MessageResponse:
    settings = get_settings()
    raw_refresh = request.cookies.get(settings.refresh_cookie_name)
    if raw_refresh:
        auth_service.revoke_session(db, raw_refresh)
    clear_auth_cookies(response)
    audit.record(db, category=LogCategory.AUTH, action="logout", request=request, message="Logout")
    db.commit()
    return MessageResponse(message="Logged out")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


# ── Two-factor authentication (TOTP / Google Authenticator) ───────────────────


@router.post("/2fa/setup", response_model=TwoFactorSetupResponse)
def setup_two_factor(user: CurrentUser, db: DbSession) -> TwoFactorSetupResponse:
    """Begin enrollment: generate a secret and the otpauth URI to show as a QR code.

    2FA is not active until confirmed via /2fa/enable with a valid code from the app.
    """
    if user.two_factor_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="2FA is already enabled"
        )
    secret = generate_totp_secret()
    user.totp_secret = secret
    db.commit()
    return TwoFactorSetupResponse(
        secret=secret,
        otpauth_uri=totp_provisioning_uri(secret, user.username),
    )


@router.post("/2fa/enable", response_model=TwoFactorEnableResponse)
def enable_two_factor(
    payload: TwoFactorEnableRequest, request: Request, user: CurrentUser, db: DbSession
) -> TwoFactorEnableResponse:
    """Confirm enrollment with a code from the authenticator app, then turn 2FA on."""
    if user.two_factor_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="2FA is already enabled"
        )
    if not user.totp_secret:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Start setup first")
    if not verify_totp(user.totp_secret, payload.code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid code — try again"
        )

    recovery_codes = generate_recovery_codes()
    user.totp_recovery_codes = [hash_recovery_code(c) for c in recovery_codes]
    user.totp_enabled = True
    audit.record(
        db,
        category=LogCategory.AUTH,
        action="2fa_enable",
        user_id=user.id,
        request=request,
        message=f"{user.username} enabled two-factor authentication",
    )
    db.commit()
    # The plaintext recovery codes are returned exactly once, here.
    return TwoFactorEnableResponse(recovery_codes=recovery_codes)


@router.post("/2fa/disable", response_model=MessageResponse)
def disable_two_factor(
    payload: TwoFactorDisableRequest, request: Request, user: CurrentUser, db: DbSession
) -> MessageResponse:
    """Turn 2FA off. Requires the account password to re-authenticate the action."""
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Incorrect password")
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_recovery_codes = None
    audit.record(
        db,
        category=LogCategory.AUTH,
        action="2fa_disable",
        user_id=user.id,
        request=request,
        message=f"{user.username} disabled two-factor authentication",
    )
    db.commit()
    return MessageResponse(message="Two-factor authentication disabled")


@router.post("/password", response_model=MessageResponse)
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: CurrentUser,
    db: DbSession,
) -> MessageResponse:
    if not verify_password(payload.current_password, user.password_hash):
        audit.record(
            db,
            category=LogCategory.AUTH,
            action="password_change",
            status=LogStatus.DENIED,
            user_id=user.id,
            request=request,
            message="Incorrect current password",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect"
        )

    user.password_hash = hash_password(payload.new_password)
    # Sign out everywhere else, but keep the person who just proved who they are signed in here.
    raw = request.cookies.get(get_settings().refresh_cookie_name)
    current = (
        db.scalar(select(SessionModel).where(SessionModel.refresh_token_hash == hash_token(raw)))
        if raw
        else None
    )
    auth_service.revoke_all_sessions(
        db,
        user.id,
        except_session_id=current.id if current and current.user_id == user.id else None,
    )
    audit.record(
        db,
        category=LogCategory.AUTH,
        action="password_change",
        status=LogStatus.SUCCESS,
        user_id=user.id,
        request=request,
        message="Password changed",
    )
    db.commit()
    return MessageResponse(message="Password changed. Other devices were signed out.")


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(request: Request, user: CurrentUser, db: DbSession) -> list[SessionOut]:
    settings = get_settings()
    current_hash = None
    if raw := request.cookies.get(settings.refresh_cookie_name):
        current_hash = hash_token(raw)

    active = [s for s in user.sessions if s.is_active]
    active.sort(key=lambda s: s.created_at, reverse=True)
    return [
        SessionOut.from_session(s, current=(s.refresh_token_hash == current_hash)) for s in active
    ]
