"""FastAPI wiring for authentication. A thin wrapper around auth.py (which holds all the logic).

The auth routes are exercised with FastAPI TestClient in tests/test_api_integration.py.
Run the remaining browser/SMTP checks in TEST_REPORT.md before deployment.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import os
import auth
import db
import mailer

CFG = auth.AuthConfig.from_env()
UNSAFE_METHODS = ("POST", "PUT", "PATCH", "DELETE")


def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def csrf_guard(request: Request):
    """Reject cross-site state-changing requests (cookies are also SameSite=Lax)."""
    if request.method in UNSAFE_METHODS:
        if not auth.origin_allowed(request.headers.get("origin"), request.headers.get("host"), CFG.allowed_origins):
            raise HTTPException(status_code=403, detail="Cross-site request blocked.")


def current_user(request: Request, conn=Depends(get_conn)):
    user = auth.authenticate(conn, request.cookies.get(CFG.cookie_name), CFG)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in.")
    return user


def install_error_handlers(app):
    """Default 422 responses echo the submitted input (which could be a password). Return a generic one."""
    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "Invalid request."})


router = APIRouter(dependencies=[Depends(csrf_guard)])


class Credentials(BaseModel):
    email: str
    password: str


class VerifyEmailIn(BaseModel):
    token: str


class ForgotPasswordIn(BaseModel):
    email: str


class ResetPasswordIn(BaseModel):
    token: str
    new_password: str


def _http_error(err: auth.AuthError):
    status, message = auth.error_to_http(err)
    return HTTPException(status_code=status, detail=message)


@router.post("/auth/register", status_code=201)
def register(body: Credentials, conn=Depends(get_conn)):
    try:
        user_id = auth.register(conn, body.email, body.password, CFG)
        token = auth.issue_email_token(conn, user_id, "verify_email")
        row = conn.execute("SELECT email FROM users WHERE id=?", (user_id,)).fetchone()
        base = os.getenv("NEURONOX_PUBLIC_URL", "http://localhost:8000").rstrip("/")
        sent = True
        try:
            mailer.send_email(row["email"], "Verify your Neuronox email",
                              f"Verify your email: {base}/?verify={token}")
        except mailer.MailError:
            sent = False
    except auth.AuthError as e:
        raise _http_error(e)
    return {"ok": True, "verification_email_sent": sent}


@router.post("/auth/verify-email")
def verify_email(body: VerifyEmailIn, conn=Depends(get_conn)):
    try:
        auth.verify_email_token(conn, body.token)
    except auth.AuthError:
        raise HTTPException(status_code=400, detail="Verification link is invalid or expired.")
    return {"ok": True, "email_verified": True}


@router.post("/auth/verification/resend")
def resend_verification(user=Depends(current_user), conn=Depends(get_conn)):
    row = conn.execute("SELECT email,email_verified_at FROM users WHERE id=?", (user["id"],)).fetchone()
    if row["email_verified_at"] is not None:
        return {"ok": True}
    try:
        token = auth.issue_email_token(conn, user["id"], "verify_email")
    except auth.AuthError as e:
        raise _http_error(e)
    base = os.getenv("NEURONOX_PUBLIC_URL", "http://localhost:8000").rstrip("/")
    try:
        mailer.send_email(row["email"], "Verify your Neuronox email", f"Verify your email: {base}/?verify={token}")
    except mailer.MailError:
        raise HTTPException(status_code=503, detail="Email delivery is not configured.")
    return {"ok": True}


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotPasswordIn, conn=Depends(get_conn)):
    token = auth.request_password_reset(conn, body.email)
    if token:
        row = conn.execute("SELECT email FROM users WHERE id=(SELECT user_id FROM email_tokens WHERE token_hash=?)",
                           (auth._hash_token(token),)).fetchone()
        if row:
            base = os.getenv("NEURONOX_PUBLIC_URL", "http://localhost:8000").rstrip("/")
            try:
                mailer.send_email(row["email"], "Reset your Neuronox password",
                                  f"Reset your password: {base}/?reset={token}")
            except mailer.MailError:
                pass
    return {"ok": True, "message": "If the account exists, password reset instructions will be sent."}


@router.post("/auth/reset-password")
def reset_password(body: ResetPasswordIn, conn=Depends(get_conn)):
    try:
        auth.reset_password(conn, body.token, body.new_password, CFG)
    except auth.AuthError:
        raise HTTPException(status_code=400, detail="Reset link is invalid, expired, or password is not accepted.")
    return {"ok": True}


@router.get("/auth/dev-outbox")
def get_dev_outbox(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if os.getenv("NEURONOX_DEV_MAIL", "0") != "1" or not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        return {"messages": mailer.dev_outbox()}
    except mailer.MailError:
        raise HTTPException(status_code=404, detail="Not found.")


@router.post("/auth/login")
def login(body: Credentials, response: Response, conn=Depends(get_conn)):
    try:
        token, user = auth.login(conn, body.email, body.password, CFG)
    except auth.AuthError as e:
        raise _http_error(e)
    response.set_cookie(value=token, **auth.session_cookie_kwargs(CFG))
    response.headers["Cache-Control"] = "no-store"
    return {"user": user}                      # the token travels only in the HttpOnly cookie


@router.post("/auth/logout")
def logout(request: Request, response: Response, conn=Depends(get_conn)):
    auth.logout(conn, request.cookies.get(CFG.cookie_name))
    response.delete_cookie(CFG.cookie_name, path="/")
    return {"ok": True}


@router.post("/auth/logout-all")
def logout_all(response: Response, user=Depends(current_user), conn=Depends(get_conn)):
    auth.logout_all(conn, user["id"])
    response.delete_cookie(CFG.cookie_name, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(response: Response, user=Depends(current_user)):
    response.headers["Cache-Control"] = "no-store"
    return {"user": user}


# --- conversations: metadata only for now (message storage arrives with Step 4 privacy work) ---
@router.post("/conversations", status_code=201)
def create_conversation(user=Depends(current_user), conn=Depends(get_conn)):
    return {"id": auth.create_conversation(conn, user["id"])}


@router.get("/conversations")
def list_conversations(user=Depends(current_user), conn=Depends(get_conn)):
    return {"conversations": auth.list_conversations(conn, user["id"])}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    conv = auth.get_conversation(conn, user["id"], conversation_id)
    if conv is None:                            # not yours and non-existent look the same
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    if not auth.delete_conversation(conn, user["id"], conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"ok": True}
