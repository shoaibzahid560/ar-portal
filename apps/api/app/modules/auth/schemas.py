import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.core.schemas import NamedRef, RoleRef


class MeUser(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    employee_code: str | None
    phone: str | None
    # Set after an administrator gave or reset the password: the web app asks for a new one first.
    password_must_change: bool = False


class MeExtraRole(BaseModel):
    role: RoleRef
    practice: NamedRef | None


class MeResponse(BaseModel):
    """Everything the web app needs to draw the shell for the signed-in person."""

    user: MeUser
    role: RoleRef
    extra_roles: list[MeExtraRole] = []
    permissions: list[str]
    practices: list[NamedRef]
    teams: list[NamedRef]


class SignInOptions(BaseModel):
    """What the login page offers. Email and password always; Google only when switched on."""

    google: bool


class PasswordLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class PasswordLoginResult(BaseModel):
    must_change_password: bool


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


class PasswordSet(BaseModel):
    """A temporary password an administrator gives. The person must change it at their next sign-in."""

    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=200)
