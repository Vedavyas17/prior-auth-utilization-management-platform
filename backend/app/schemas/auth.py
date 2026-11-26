"""Sign-in: username + password for ONE portal. An account only ever works in its own portal (role-based access)."""

import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.constants import (
    EMAIL_RE,
    EMAIL_RULE,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    PASSWORD_RULE,
    USERNAME_RE,
    USERNAME_RULE,
)

Portal = Literal["provider", "reviewer", "admin"]


def check_username(v: str) -> str:
    v = v.strip().lower()
    if not USERNAME_RE.match(v):
        raise ValueError(USERNAME_RULE)
    return v


def check_email(v: str) -> str:
    v = v.strip().lower()
    if len(v) > 120 or not EMAIL_RE.match(v):
        raise ValueError(EMAIL_RULE)
    return v


def check_password(v: str) -> str:
    if (
        not PASSWORD_MIN_LENGTH <= len(v) <= PASSWORD_MAX_LENGTH
        or not re.search(r"[A-Za-z]", v)
        or not re.search(r"\d", v)
    ):
        raise ValueError(PASSWORD_RULE)
    return v


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str = Field(max_length=120, description="The username OR the email address of the account.")
    password: str = Field(max_length=128)
    portal: Portal = Field(description="The portal being entered. The account's role must match it.")
    facility_id: uuid.UUID | None = Field(
        default=None, description="Provider portal: the facility chosen on the picker."
    )


class SessionUserOut(BaseModel):
    id: uuid.UUID
    username: str
    email: str | None = None
    display_name: str
    role: str
    facility_id: uuid.UUID | None = None
    facility_name: str | None = None


class LoginOut(BaseModel):
    token: str
    user: SessionUserOut


class FacilityChoiceOut(BaseModel):
    id: uuid.UUID
    name: str
    state: str
