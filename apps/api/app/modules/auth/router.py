from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse

from app.core.config import get_settings
from app.core.context import SESSION_COOKIE, CurrentCtx
from app.core.db import DbSession
from app.core.schemas import NamedRef, RoleRef
from app.core.security import new_token
from app.modules.auth import google, repository, service
from app.modules.auth.schemas import (
    MeExtraRole,
    MeResponse,
    MeUser,
    PasswordChange,
    PasswordLogin,
    PasswordLoginResult,
    SignInOptions,
)
from app.modules.users.repository import extra_roles_for

router = APIRouter(prefix="/auth", tags=["auth"])

OAUTH_COOKIE = "ar_oauth"
OAUTH_COOKIE_MAX_AGE = 600  # seconds the person has to finish choosing their Google account


def _login_error(reason: str) -> RedirectResponse:
    response = RedirectResponse(f"/login?error={reason}", status_code=303)
    response.delete_cookie(OAUTH_COOKIE, path="/api/auth")
    return response


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.session_lifetime().total_seconds()),
        path="/",
        httponly=True,
        secure=not get_settings().is_local,
        samesite="lax",
    )


@router.get("/options", response_model=SignInOptions)
async def sign_in_options() -> SignInOptions:
    """Public. Which ways of signing in the login page shows."""
    return SignInOptions(google=get_settings().google_sign_in)


@router.post("/password/login", response_model=PasswordLoginResult)
async def password_login(
    body: PasswordLogin, request: Request, response: Response, db: DbSession
) -> PasswordLoginResult:
    """Public. Signs in with the email and password an administrator gave. Starts a session cookie."""
    try:
        token, user = await service.password_sign_in(
            db,
            body.email,
            body.password,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    except service.PasswordSignInError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(error)) from None
    _set_session_cookie(response, token)
    return PasswordLoginResult(must_change_password=user.password_must_change)


@router.post("/password/change", status_code=204)
async def change_password(ctx: CurrentCtx, body: PasswordChange) -> Response:
    """The signed-in person chooses a new password. Required after an administrator gave one."""
    try:
        await service.change_password(
            ctx.db,
            service.ActiveSession(session=ctx.session, user=ctx.user),
            body.current_password,
            body.new_password,
        )
    except service.PasswordSignInError as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    return Response(status_code=204)


@router.get("/google/login")
async def google_login(client: bool = False) -> RedirectResponse:
    """Public. Sends the browser to Google's account chooser (?client=true for client staff)."""
    settings = get_settings()
    if not settings.google_sign_in:
        return _login_error("google_off")
    state, verifier = new_token(), new_token()
    response = RedirectResponse(
        google.authorization_url(state, verifier, company=not client), status_code=303
    )
    response.set_cookie(
        OAUTH_COOKIE,
        f"{state}.{verifier}",
        max_age=OAUTH_COOKIE_MAX_AGE,
        path="/api/auth",
        httponly=True,
        secure=not settings.is_local,
        samesite="lax",
    )
    return response


@router.get("/google/callback")
async def google_callback(request: Request, db: DbSession) -> RedirectResponse:
    """Public. Google sends the browser back here; a session starts if the person is allowed in."""
    if not get_settings().google_sign_in:
        return _login_error("google_off")
    stored_state, _, verifier = request.cookies.get(OAUTH_COOKIE, "").partition(".")
    code = request.query_params.get("code")
    if not stored_state or not verifier or request.query_params.get("state") != stored_state:
        return _login_error("state")
    if not code:
        return _login_error("google")

    try:
        identity = await google.exchange_code(code, verifier)
    except google.GoogleSignInError:
        return _login_error("google")

    token, denial = await service.sign_in(
        db,
        identity,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    if token is None:
        return _login_error(str(denial))

    response = RedirectResponse("/dashboard", status_code=303)
    response.delete_cookie(OAUTH_COOKIE, path="/api/auth")
    _set_session_cookie(response, token)
    return response


@router.post("/logout", status_code=204)
async def logout(request: Request, db: DbSession) -> Response:
    """Ends the current session. Safe to call when already signed out."""
    token = request.cookies.get(SESSION_COOKIE)
    active = await service.resume(db, token) if token else None
    if active is not None:
        await service.sign_out(db, active)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeResponse)
async def me(ctx: CurrentCtx) -> MeResponse:
    """The signed-in person, their role and permissions, and the practices and teams they can see."""
    practices = await repository.get_user_practices(ctx.db, ctx.user.id)
    teams = await repository.get_user_teams(ctx.db, ctx.user.id)
    return MeResponse(
        user=MeUser.model_validate(ctx.user, from_attributes=True),
        role=RoleRef(key=ctx.role.key, name=ctx.role.name),
        extra_roles=[
            MeExtraRole(
                role=RoleRef(key=key, name=name),
                practice=NamedRef(id=practice_id, name=practice_name) if practice_id else None,
            )
            for key, name, practice_id, practice_name in (await extra_roles_for(ctx.db, [ctx.user.id])).get(
                ctx.user.id, []
            )
        ],
        permissions=sorted(await _effective(ctx)),
        practices=[NamedRef(id=p.id, name=p.name) for p in practices],
        teams=[NamedRef(id=t.id, name=t.name) for t in teams],
    )


async def _effective(ctx: CurrentCtx) -> set[str]:
    """What the screens should offer. A client admin's user management only counts once delegated."""
    held = set(ctx.permissions)
    if ctx.user.client_org_id is not None and "client_users.manage" in held:
        from app.modules.clients.models import ClientOrganisation

        org = await ctx.db.get(ClientOrganisation, ctx.user.client_org_id)
        if org is None or not org.users_delegated:
            held.discard("client_users.manage")
    return held
