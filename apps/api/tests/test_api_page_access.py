"""Every role against every page's API: the server, not the menu, decides who gets in."""
import pytest

ROLES = ["project_manager", "process_excellence", "team_member", "admin"]
USER_FOR = {"project_manager": "amaya", "process_excellence": "whitney", "team_member": "carlos", "admin": "admin"}

# endpoint -> roles allowed
PAGES = {
    "/api/summary": {"project_manager", "process_excellence", "admin"},
    "/api/dashboards": {"project_manager", "process_excellence", "admin"},
    "/api/reports/sources": {"project_manager", "process_excellence", "admin"},
    "/api/ai/status": {"project_manager", "admin"},
    "/api/import/types": {"admin"},
    "/api/import/history": {"admin"},
    "/api/tickets": set(ROLES),
    "/api/tickets/filters": set(ROLES),
    "/api/auth/me": set(ROLES),
}


@pytest.mark.parametrize("path", PAGES)
@pytest.mark.parametrize("role", ROLES)
def test_role_gets_in_only_where_allowed(as_user, path, role):
    status = as_user(USER_FOR[role]).get(path).status_code
    if role in PAGES[path]:
        assert status == 200, f"{role} should reach {path}"
    else:
        assert status == 403, f"{role} must not reach {path}"


@pytest.mark.parametrize("path", PAGES)
def test_signed_out_visitors_get_401(client, path):
    from fastapi.testclient import TestClient
    from app.main import app

    assert TestClient(app).get(path).status_code == 401


@pytest.mark.parametrize("role", [r for r in ROLES if r != "admin"])
def test_only_admin_can_start_an_import(as_user, role):
    c = as_user(USER_FOR[role])
    for path in ("/api/import/incident", "/api/import/incident/check"):
        r = c.post(path, content=b"Number\nINC1\n", headers={"Content-Type": "text/csv"})
        assert r.status_code == 403
