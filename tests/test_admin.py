from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqladmin import Admin
from starlette.requests import Request

from app.admin import (
    ADMIN_SESSION_KEY,
    AdminAuth,
    MessageAdmin,
    PhoneAdmin,
    UserAdmin,
    UserPreferenceAdmin,
    configure_admin,
)
from app.db.session import Base


def _build_admin_app() -> tuple[FastAPI, Admin]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    app = FastAPI()
    admin = configure_admin(app, admin_engine=engine, username="admin", password="secret")

    return app, admin


def _build_request(
    *,
    method: str,
    path: str,
    session: dict[str, str] | None = None,
    form_data: str = "",
) -> Request:
    body = form_data.encode("utf-8")
    headers = [
        (b"content-type", b"application/x-www-form-urlencoded"),
        (b"content-length", str(len(body)).encode("utf-8")),
    ]

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": headers,
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
        "session": {} if session is None else session,
    }

    return Request(scope, receive=receive)


async def test_admin_auth_login_sets_session_for_valid_credentials() -> None:
    auth = AdminAuth("admin", "secret")
    request = _build_request(
        method="POST",
        path="/admin/login",
        form_data="username=admin&password=secret",
    )

    result = await auth.login(request)

    assert result is True
    assert request.session[ADMIN_SESSION_KEY] == "admin"


async def test_admin_auth_rejects_missing_or_invalid_session() -> None:
    auth = AdminAuth("admin", "secret")
    unauthenticated_request = _build_request(method="GET", path="/admin", session={})
    authenticated_request = _build_request(
        method="GET",
        path="/admin",
        session={ADMIN_SESSION_KEY: "admin"},
    )

    assert await auth.authenticate(unauthenticated_request) is False
    assert await auth.authenticate(authenticated_request) is True


def test_admin_registers_expected_views_permissions_and_routes() -> None:
    app, admin = _build_admin_app()

    views = {type(view): view for view in admin.views}
    admin_paths = {route.path for route in app.routes}

    assert any(path.startswith("/admin") for path in admin_paths)
    assert PhoneAdmin in views
    assert UserAdmin in views
    assert UserPreferenceAdmin in views
    assert MessageAdmin in views
    assert views[PhoneAdmin].can_create is True
    assert views[PhoneAdmin].can_edit is True
    assert views[PhoneAdmin].can_delete is True
    assert views[MessageAdmin].can_create is False
    assert views[MessageAdmin].can_edit is False
    assert views[MessageAdmin].can_delete is False
