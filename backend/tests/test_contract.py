import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from app.errors import ErrorCode
from app.main import ROUTERS
from app.models.enums import Role
from app.security.permissions import ROLE_PERMISSIONS, Permission

ROOT = Path(__file__).resolve().parents[2]  # repository root (docs/ lives there)
ALL_ROUTES = [r for router in ROUTERS for r in router.routes if isinstance(r, APIRoute)]


def _permissions_required(route: APIRoute) -> set[Permission]:
    found, stack = set(), list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if hasattr(dep.call, "required_permission"):
            found.add(dep.call.required_permission)
        stack.extend(dep.dependencies)
    return found


@pytest.mark.parametrize("route", ALL_ROUTES, ids=lambda r: f"{sorted(r.methods)[0]} {r.path}")
def test_every_route_declares_a_permission_that_some_role_holds(route):
    """A new route without `require(...)` fails here, the way an untagged route would otherwise fail only at runtime."""
    perms = _permissions_required(route)
    assert len(perms) == 1, "route must declare exactly one permission via require()"
    assert any(perms <= held for held in ROLE_PERMISSIONS.values()), "no role holds this permission"


def test_every_permission_is_granted_to_some_role_and_used_by_some_route():
    granted = set().union(*ROLE_PERMISSIONS.values())
    used = set().union(*(_permissions_required(r) for r in ALL_ROUTES))
    assert granted == set(Permission) == used


def test_roles_do_not_share_write_permissions():
    """Each audience's capabilities evolve independently; overlapping grants would couple their roadmaps."""
    assert not (ROLE_PERMISSIONS[Role.REVIEWER] & ROLE_PERMISSIONS[Role.ADMIN] - {Permission.DOCUMENT_READ})
    assert not (ROLE_PERMISSIONS[Role.PROVIDER_OFFICE] & ROLE_PERMISSIONS[Role.MEMBER])


def test_error_catalogue_documents_every_error_code():
    catalogue = (ROOT / "docs" / "ERROR_CODES.md").read_text()
    documented = set(re.findall(r"`([A-Z_]{4,})`", catalogue))
    assert {c.value for c in ErrorCode} <= documented


def test_unknown_route_and_health_use_the_standard_envelope(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"]["tracking_id"] == r.headers["X-Tracking-Id"]


def test_openapi_documents_error_shape_for_partners(client):
    spec = client.get("/openapi.json").json()
    post = spec["paths"]["/v1/provider/cases"]["post"]
    assert "422" in post["responses"] and "idempotency-key" in {p["name"].lower() for p in post["parameters"]}
