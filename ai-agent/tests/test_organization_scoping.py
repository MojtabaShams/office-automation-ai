from __future__ import annotations

import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.dependencies import db_session
from app.core.exceptions import Conflict, ValidationError
from app.models.organization import Organization
from app.models.role import Role, RolePermission
from app.models.user import AuthSession, User
from app.repositories import organization_repo, role_repo, user_repo
from app.schemas.organizations import OrganizationCreateRequest
from app.services import organization_service, role_service, user_service


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for model in (Organization, Role, RolePermission, User, AuthSession):
        model.__table__.create(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_role_and_user_must_share_an_organization_and_id_is_digits_only(db: Session) -> None:
    first = organization_service.create_organization(
        db,
        name="سازمان یک",
        slug="org-one",
        logo_url=None,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )
    second = organization_service.create_organization(
        db,
        name="سازمان دو",
        slug="org-two",
        logo_url=None,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )

    role_one = role_repo.create_role(
        db,
        code="role_one",
        name="نقش یک",
        organization_id=first["id"],
    )
    role_two = role_repo.create_role(
        db,
        code="role_two",
        name="نقش دو",
        organization_id=second["id"],
    )

    roles = role_service.list_roles(db, organization_id=first["id"])
    assert [role["id"] for role in roles] == [role_one.id]

    user = user_service.create_user(
        db,
        full_name="کاربر آزمایشی",
        mobile="09123456789",
        national_id="0000000000",
        password="Strong@12345",
        role_id=role_one.id,
        organization_id=first["id"],
    )
    assert user["username"] == "user_09123456789"
    assert user["nationalId"] == "0000000000"
    assert user["organizationId"] == first["id"]
    assert user["organizationName"] == "سازمان یک"
    assert user["role"] == "نقش یک"
    assert user["avatar"] == ""
    assert user["status"] == "active"
    assert user["createdAt"]

    updated = organization_service.update_organization(
        db,
        organization_repo.get_organization(db, first["id"]),
        {"name": "سازمان یک ویرایش‌شده", "address": "تهران"},
    )
    assert updated["name"] == "سازمان یک ویرایش‌شده"
    assert updated["address"] == "تهران"

    with pytest.raises(ValidationError, match="سازمان دیگری"):
        user_service.create_user(
            db,
            full_name="کاربر نقش ناسازگار",
            mobile="09123456780",
            national_id="0000000001",
            password="Strong@12345",
            role_id=role_two.id,
            organization_id=first["id"],
        )

    with pytest.raises(ValidationError, match="کد ملی"):
        user_service.create_user(
            db,
            full_name="کاربر کد نامعتبر",
            mobile="09123456781",
            national_id="12345678x0",
            password="Strong@12345",
            role_id=role_one.id,
            organization_id=first["id"],
        )

    with pytest.raises(Conflict, match="کاربر و"):
        organization_service.delete_organization(
            db, organization_repo.get_organization(db, first["id"])
        )

    empty_organization = organization_service.create_organization(
        db,
        name="سازمان خالی",
        slug="org-empty",
        logo_url=None,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )
    deleted = organization_service.delete_organization(
        db, organization_repo.get_organization(db, empty_organization["id"])
    )
    assert deleted["id"] == empty_organization["id"]


def test_legacy_default_organization_is_created_once(db: Session) -> None:
    first = organization_repo.ensure_default_organization(db)
    second = organization_repo.ensure_default_organization(db)

    assert first.id == second.id == organization_repo.DEFAULT_ORGANIZATION_ID
    assert first.slug == "default"


def test_organization_logo_accepts_compressed_image_data_url(db: Session) -> None:
    image = b"\x89PNG\r\n\x1a\n" + bytes(400)
    logo_url = f"data:image/png;base64,{base64.b64encode(image).decode('ascii')}"
    request = OrganizationCreateRequest(
        name="سازمان دارای لوگو",
        slug="org-with-logo",
        logo_url=logo_url,
    )
    assert request.logo_url == logo_url

    created = organization_service.create_organization(
        db,
        name="سازمان دارای لوگو",
        slug="org-with-logo",
        logo_url=logo_url,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )

    assert len(logo_url) > 500
    assert created["logoUrl"] == logo_url

    organization = organization_repo.get_organization(db, created["id"])
    with pytest.raises(ValidationError, match="محتوای فایل"):
        organization_service.update_organization(
            db,
            organization,
            {"logo_url": "data:image/png;base64,aGVsbG8="},
        )


def test_user_routes_include_legacy_employee_aliases() -> None:
    from fastapi.routing import APIRoute

    from app.api import ROUTERS
    from app.api.routers.users import router

    assert router in ROUTERS
    routes = {
        (method, route.path)
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }
    user_routes = {
        ("GET", "/api/users"),
        ("GET", "/api/users/{user_id}"),
        ("POST", "/api/users"),
        ("PATCH", "/api/users/{user_id}"),
        ("PATCH", "/api/users/{user_id}/status"),
        ("DELETE", "/api/users/{user_id}"),
    }

    assert user_routes <= routes
    assert {
        (method, path.replace("/api/users", "/api/employees", 1))
        for method, path in user_routes
    } <= routes


def test_user_crud_http_routes_work_with_isolated_sqlite(db: Session) -> None:
    from app.api.routers.users import router
    from app.core.exceptions import register_exception_handlers

    organization = organization_service.create_organization(
        db,
        name="سازمان آزمون",
        slug="org-crud",
        logo_url=None,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )
    role = role_repo.create_role(
        db,
        code="employee",
        name="کارشناس",
        organization_id=organization["id"],
    )
    actor = user_repo.create_user(
        db,
        full_name="مدیر آزمون",
        username="admin_test",
        mobile="09123456789",
        national_id="0000000000",
        password_hash="test-hash",
        role_id=role.id,
        organization_id=organization["id"],
    )

    api = FastAPI()
    register_exception_handlers(api)
    api.include_router(router)

    def override_db():
        yield db

    def override_actor():
        return actor

    api.dependency_overrides[db_session] = override_db
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            if dependency.call is not db_session:
                api.dependency_overrides[dependency.call] = override_actor

    with TestClient(api) as client:
        base_user = {
            "full_name": "کاربر CRUD",
            "mobile": "09123456780",
            "national_id": "0000000001",
            "password": "Strong@12345",
            "role_id": role.id,
            "organization_id": organization["id"],
        }
        invalid_avatar = client.post(
            "/api/users",
            json={**base_user, "avatar": "https://example.com/avatar.png"},
        )
        assert invalid_avatar.status_code == 422

        avatar = "data:image/jpeg;base64,ZmFrZQ=="
        created = client.post(
            "/api/users",
            json={**base_user, "avatar": avatar},
        )
        assert created.status_code == 200, created.text
        user = created.json()["user"]
        assert user["avatar"] == avatar

        listed = client.get("/api/users?q=کاربر%20CRUD")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()["users"]] == [user["id"]]

        legacy_list = client.get("/api/employees?q=کاربر%20CRUD")
        assert legacy_list.status_code == 200
        assert legacy_list.json()["users"][0]["id"] == user["id"]

        detail = client.get(f"/api/users/{user['id']}")
        assert detail.status_code == 200
        assert detail.json()["user"]["username"] == "user_09123456780"

        updated = client.patch(
            f"/api/users/{user['id']}",
            json={
                "full_name": "کاربر ویرایش‌شده",
                "is_active": False,
                "avatar": "data:image/webp;base64,AA==",
            },
        )
        assert updated.status_code == 200
        assert updated.json()["user"]["fullName"] == "کاربر ویرایش‌شده"
        assert updated.json()["user"]["status"] == "inactive"
        assert updated.json()["user"]["avatar"] == "data:image/webp;base64,AA=="

        cleared = client.patch(
            f"/api/users/{user['id']}",
            json={"avatar": ""},
        )
        assert cleared.status_code == 200
        assert cleared.json()["user"]["avatar"] == ""

        deleted = client.delete(f"/api/users/{user['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["id"] == user["id"]
        assert client.get(f"/api/users/{user['id']}").status_code == 404


def test_admin_users_and_roles_page_reads_and_organization_crud(db: Session) -> None:
    from app.api.routers import organizations, roles, users
    from app.core.exceptions import register_exception_handlers

    organization = organization_service.create_organization(
        db,
        name="سازمان صفحه",
        slug="org-admin-page",
        logo_url=None,
        address=None,
        phone=None,
        email=None,
        description=None,
        is_active=True,
    )
    role = role_repo.create_role(
        db,
        code="employee",
        name="کارشناس",
        organization_id=organization["id"],
    )
    user_repo.create_user(
        db,
        full_name="مدیر صفحه",
        username="admin_page",
        mobile="09123456789",
        national_id="0000000000",
        password_hash="test-hash",
        role_id=role.id,
        organization_id=organization["id"],
    )

    api = FastAPI()
    register_exception_handlers(api)
    routers = (organizations.router, roles.router, users.router)
    for api_router in routers:
        api.include_router(api_router)

    def override_db():
        yield db

    def override_actor():
        return user_repo.get_user_by_username(db, "admin_page")

    api.dependency_overrides[db_session] = override_db
    for api_router in routers:
        for route in api_router.routes:
            for dependency in route.dependant.dependencies:
                if dependency.call is not db_session:
                    api.dependency_overrides[dependency.call] = override_actor

    with TestClient(api) as client:
        organizations_response = client.get("/api/organizations?active_only=false")
        roles_response = client.get("/api/roles")
        users_response = client.get("/api/users")

        assert organizations_response.status_code == 200
        assert roles_response.status_code == 200
        assert users_response.status_code == 200
        assert organizations_response.json()["organizations"][0]["id"] == organization["id"]
        assert roles_response.json()["roles"][0]["organizationName"] == "سازمان صفحه"
        assert users_response.json()["users"][0]["username"] == "admin_page"

        created = client.post(
            "/api/organizations",
            json={"name": "سازمان جدید", "slug": "org-new"},
        )
        assert created.status_code == 200, created.text
        organization_id = created.json()["organization"]["id"]

        updated = client.patch(
            f"/api/organizations/{organization_id}",
            json={"name": "سازمان ویرایش‌شده"},
        )
        assert updated.status_code == 200
        assert updated.json()["organization"]["name"] == "سازمان ویرایش‌شده"

        deleted = client.delete(f"/api/organizations/{organization_id}")
        assert deleted.status_code == 200
        assert deleted.json()["id"] == organization_id


def test_fastapi_app_exposes_admin_api_paths() -> None:
    from app.main import app

    paths = app.openapi()["paths"]
    expected_methods = {
        "/api/organizations": {"get", "post"},
        "/api/organizations/{organization_id}": {"patch", "delete"},
        "/api/roles": {"get", "post"},
        "/api/users": {"get", "post"},
        "/api/users/{user_id}": {"get", "patch", "delete"},
    }

    for path, methods in expected_methods.items():
        assert methods <= paths[path].keys()
