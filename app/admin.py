from __future__ import annotations

from hashlib import sha256
from secrets import compare_digest
from typing import Any

from fastapi import FastAPI
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from starlette.requests import Request

from app.config import get_settings
from app.db.models import Message, Phone, User, UserPreference
from app.db.session import engine as default_engine

ADMIN_SESSION_KEY = "sqladmin_admin_username"


def _build_admin_secret(username: str, password: str) -> str:
    payload = f"{username}:{password}:sqladmin-session"
    return sha256(payload.encode("utf-8")).hexdigest()


class AdminAuth(AuthenticationBackend):
    def __init__(self, username: str, password: str) -> None:
        self._username = username
        self._password = password
        super().__init__(secret_key=_build_admin_secret(username, password))

    async def login(self, request: Request) -> bool:
        form = await request.form()
        username = str(form.get("username", ""))
        password = str(form.get("password", ""))

        if not self._username or not self._password:
            return False
        if not compare_digest(username, self._username):
            return False
        if not compare_digest(password, self._password):
            return False

        request.session.update({ADMIN_SESSION_KEY: self._username})
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        session_username = request.session.get(ADMIN_SESSION_KEY)
        if not self._username or not self._password:
            return False
        if not isinstance(session_username, str):
            return False
        return compare_digest(session_username, self._username)


class PhoneAdmin(ModelView, model=Phone):
    name = "Phone"
    name_plural = "Phones"
    column_list = [
        Phone.id,
        Phone.brand,
        Phone.model,
        Phone.price,
        Phone.ram,
        Phone.storage,
        Phone.is_available,
        Phone.created_at,
    ]
    column_searchable_list = [Phone.brand, Phone.model, Phone.processor, Phone.os]
    column_sortable_list = [
        Phone.id,
        Phone.brand,
        Phone.model,
        Phone.price,
        Phone.ram,
        Phone.storage,
        Phone.created_at,
    ]
    form_excluded_columns = [Phone.created_at]


class UserAdmin(ModelView, model=User):
    name = "User"
    name_plural = "Users"
    can_create = False
    can_delete = False
    column_list = [
        User.id,
        User.telegram_id,
        User.username,
        User.first_name,
        User.language,
        User.created_at,
    ]
    column_searchable_list = [User.username, User.first_name]
    column_sortable_list = [
        User.id,
        User.telegram_id,
        User.username,
        User.first_name,
        User.language,
        User.created_at,
    ]
    form_excluded_columns = [User.created_at, User.messages, User.preferences]


class UserPreferenceAdmin(ModelView, model=UserPreference):
    name = "User Preference"
    name_plural = "User Preferences"
    can_create = False
    can_delete = False
    column_list = [
        UserPreference.id,
        UserPreference.user_id,
        UserPreference.preferred_brand,
        UserPreference.max_budget,
        UserPreference.usage_type,
        UserPreference.updated_at,
    ]
    column_searchable_list = [UserPreference.preferred_brand, UserPreference.usage_type]
    column_sortable_list = [
        UserPreference.id,
        UserPreference.max_budget,
        UserPreference.usage_type,
        UserPreference.updated_at,
    ]
    form_columns = [
        UserPreference.preferred_brand,
        UserPreference.max_budget,
        UserPreference.usage_type,
        UserPreference.notes,
    ]


class MessageAdmin(ModelView, model=Message):
    name = "Message"
    name_plural = "Messages"
    can_create = False
    can_edit = False
    can_delete = False
    can_view_details = True
    column_list = [Message.id, Message.user_id, Message.role, Message.content, Message.created_at]
    column_searchable_list = [Message.role, Message.content]
    column_sortable_list = [Message.id, Message.role, Message.created_at]


def configure_admin(
    app: FastAPI,
    *,
    admin_engine: Any | None = None,
    username: str | None = None,
    password: str | None = None,
) -> Admin:
    settings = get_settings()
    resolved_username = settings.admin_username if username is None else username
    resolved_password = settings.admin_password if password is None else password

    admin = Admin(
        app=app,
        engine=default_engine if admin_engine is None else admin_engine,
        base_url="/admin",
        title="Phone Agent Admin",
        authentication_backend=AdminAuth(resolved_username, resolved_password),
    )

    for view in (PhoneAdmin, UserAdmin, UserPreferenceAdmin, MessageAdmin):
        admin.add_view(view)

    return admin
