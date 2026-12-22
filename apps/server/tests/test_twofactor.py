"""Two-factor authentication (TOTP) tests: enroll, login challenge, recovery codes, disable."""

from __future__ import annotations

import pyotp

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME


def _fresh_login(client, code=None):
    body = {"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
    if code is not None:
        body["totp_code"] = code
    return client.post("/api/auth/login", json=body)


def test_login_has_no_mfa_by_default(admin_client):
    assert admin_client.get("/api/auth/me").json()["two_factor_enabled"] is False


def test_enroll_and_login_with_totp(admin_client, client):
    # 1) Setup returns a secret + otpauth URI branded "Mesh Share".
    setup = admin_client.post("/api/auth/2fa/setup").json()
    secret = setup["secret"]
    assert (
        "issuer=Mesh%20Share" in setup["otpauth_uri"] or "issuer=Mesh Share" in setup["otpauth_uri"]
    )

    # A wrong confirmation code is rejected; the real code enables 2FA.
    assert admin_client.post("/api/auth/2fa/enable", json={"code": "000000"}).status_code == 400
    totp = pyotp.TOTP(secret)
    enable = admin_client.post("/api/auth/2fa/enable", json={"code": totp.now()})
    assert enable.status_code == 200
    recovery_codes = enable.json()["recovery_codes"]
    assert len(recovery_codes) == 8

    assert admin_client.get("/api/auth/me").json()["two_factor_enabled"] is True

    # 2) A fresh login now needs the code: password alone → mfa_required challenge.
    r = _fresh_login(client)
    assert r.status_code == 200 and r.json().get("mfa_required") is True
    assert "ms_access" not in client.cookies  # no session issued yet

    # Wrong code → 401; correct code → full login.
    assert _fresh_login(client, code="000000").status_code == 401
    ok = _fresh_login(client, code=pyotp.TOTP(secret).now())
    assert ok.status_code == 200 and ok.json()["username"] == ADMIN_USERNAME
    assert "ms_access" in client.cookies

    # 3) Recovery code works as a one-time code, then is spent.
    code = recovery_codes[0]
    assert _fresh_login(client, code=code).status_code == 200
    assert _fresh_login(client, code=code).status_code == 401  # already used

    # 4) Disable requires the password; afterwards login needs no code again.
    assert admin_client.post("/api/auth/2fa/disable", json={"password": "wrong"}).status_code == 400
    assert (
        admin_client.post("/api/auth/2fa/disable", json={"password": ADMIN_PASSWORD}).status_code
        == 200
    )
    assert _fresh_login(client).status_code == 200  # no challenge anymore
