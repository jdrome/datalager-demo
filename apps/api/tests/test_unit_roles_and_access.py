"""Pure checks (no database): who may use which page, and the ticket-visibility rule."""
import pytest

from app import access, roles


def test_only_admin_can_use_import():
    for role, pages in roles.PAGES_BY_ROLE.items():
        assert ("import" in pages) == (role == "admin"), role


def test_ai_page_is_for_project_managers_and_admins_only():
    for role, pages in roles.PAGES_BY_ROLE.items():
        assert ("ai" in pages) == (role in ("project_manager", "admin")), role


def test_team_member_only_gets_tickets_learn_and_settings():
    assert set(roles.pages_for("team_member")) == {"tickets", "learn", "settings"}


def test_unknown_role_gets_settings_only():
    assert roles.pages_for("intruder") == ["settings"]
    assert roles.landing_for("intruder") == "settings"


@pytest.mark.parametrize("role", roles.ROLES)
def test_landing_page_is_a_page_the_role_may_use(role):
    assert roles.landing_for(role) in roles.pages_for(role)


@pytest.mark.parametrize("role", ["project_manager", "process_excellence", "admin"])
def test_high_priority_roles_see_everything(role):
    assert access.ticket_visibility({"role": role}) == ("TRUE", [])


@pytest.mark.parametrize("role", ["team_member", "some_new_role"])
def test_everyone_else_is_restricted_from_p1_and_p2(role):
    sql, params = access.ticket_visibility({"role": role})
    assert params == []
    assert "P1" in sql and "P2" in sql and "NOT IN" in sql
    assert "priority IS NULL" in sql  # changes and requests have no priority and stay visible
