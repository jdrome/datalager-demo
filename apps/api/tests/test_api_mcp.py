"""MCP server: access tokens, who may connect, what a connected tool can and cannot do."""
import json

import pytest
from fastapi.testclient import TestClient

from app import mcp_server, mcp_tokens
from app.config import settings
from tests.conftest import PASSWORD, connect

URL = "/api/mcp"


@pytest.fixture(autouse=True)
def clean(client):
    with connect() as conn:
        conn.execute("TRUNCATE api_token RESTART IDENTITY")
        conn.execute("UPDATE app_user SET active = true WHERE username <> 'retired'")
        conn.execute("UPDATE app_user SET role = 'project_manager' WHERE username = 'amaya'")
    mcp_server.clear_limits()
    yield
    mcp_server.clear_limits()


def rpc(method, params=None, id_=1):
    message = {"jsonrpc": "2.0", "method": method}
    if id_ is not None:
        message["id"] = id_
    if params is not None:
        message["params"] = params
    return message


def make_token(as_user, who="amaya", name="Claude Desktop", days=None):
    body = {"name": name}
    if days:
        body["days"] = days
    response = as_user(who).post("/api/mcp-tokens", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def token(as_user):
    return make_token(as_user)["token"]


@pytest.fixture
def plain():
    from app.main import app
    return TestClient(app)  # no cookies: this is what an external AI tool looks like


def call(plain, token, message, **kwargs):
    headers = {"Authorization": f"Bearer {token}"}
    headers.update(kwargs.pop("headers", {}))
    return plain.post(URL, json=message, headers=headers, **kwargs)


def tool(plain, token, name, arguments=None):
    response = call(plain, token, rpc("tools/call", {"name": name, "arguments": arguments or {}}))
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    return json.loads(result["content"][0]["text"]), result["isError"]


# ---------------------------------------------------------------- the switch and the front door
def test_it_is_off_unless_enabled(plain, token, monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", False)
    assert call(plain, token, rpc("ping")).status_code == 404


def test_no_token_or_a_wrong_token_is_refused(plain):
    assert plain.post(URL, json=rpc("ping")).status_code == 401
    assert call(plain, "dlg_not-a-real-token", rpc("ping")).status_code == 401
    assert call(plain, "something-else", rpc("ping")).status_code == 401
    assert plain.post(URL, json=rpc("ping")).headers["www-authenticate"] == "Bearer"


def test_guessing_tokens_gets_an_address_blocked(plain, token):
    for _ in range(20):
        assert call(plain, "dlg_guess", rpc("ping")).status_code == 401
    assert call(plain, "dlg_guess", rpc("ping")).status_code == 429
    assert call(plain, token, rpc("ping")).status_code == 429  # blocked by address, even with a good token


def test_a_login_cookie_does_not_work_on_the_mcp_door(as_user):
    # Signed in as a project manager, but without a token: refused. (Blocks cross-site tricks using the cookie.)
    assert as_user("amaya").post(URL, json=rpc("ping")).status_code == 401


def test_web_pages_from_other_sites_are_refused(plain, token, monkeypatch):
    assert call(plain, token, rpc("ping"), headers={"Origin": "https://evil.example"}).status_code == 403
    monkeypatch.setattr(settings, "mcp_allowed_origins", {"https://tool.example"})
    assert call(plain, token, rpc("ping"), headers={"Origin": "https://tool.example"}).status_code == 200


def test_only_post_is_supported(plain, token):
    assert plain.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 405
    assert plain.delete(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 405


# ---------------------------------------------------------------- who may create tokens
@pytest.mark.parametrize("who,allowed", [("amaya", True), ("admin", True), ("whitney", False), ("carlos", False)])
def test_only_roles_with_the_ai_page_can_create_tokens(as_user, who, allowed):
    response = as_user(who).post("/api/mcp-tokens", json={"name": "x"})
    assert (response.status_code == 200) is allowed
    if not allowed:
        assert response.status_code == 403


def test_a_token_cannot_create_tokens_or_use_the_web_api(plain, token):
    headers = {"Authorization": f"Bearer {token}"}
    assert plain.post("/api/mcp-tokens", json={"name": "x"}, headers=headers).status_code == 401
    assert plain.get("/api/tickets", headers=headers).status_code == 401


def test_the_secret_is_shown_once_and_never_stored(as_user):
    created = make_token(as_user)
    assert created["token"].startswith("dlg_") and len(created["token"]) > 40
    listed = as_user("amaya").get("/api/mcp-tokens").json()["tokens"]
    assert listed[0]["id"] == created["id"] and "token" not in listed[0]
    assert created["token"] not in json.dumps(listed)
    with connect() as conn:
        stored = conn.execute("SELECT token_hash, hint FROM api_token").fetchone()
    assert created["token"] not in stored and stored[0] == mcp_tokens.fingerprint(created["token"])


def test_you_only_see_and_revoke_your_own_tokens(as_user):
    mine = make_token(as_user, "amaya")
    theirs = make_token(as_user, "admin")
    assert [t["id"] for t in as_user("amaya").get("/api/mcp-tokens").json()["tokens"]] == [mine["id"]]
    assert as_user("amaya").delete(f"/api/mcp-tokens/{theirs['id']}").status_code == 404
    assert as_user("amaya").delete(f"/api/mcp-tokens/{mine['id']}").status_code == 200


def test_at_most_five_active_tokens(as_user):
    for i in range(5):
        make_token(as_user, name=f"t{i}")
    assert as_user("amaya").post("/api/mcp-tokens", json={"name": "sixth"}).status_code == 409


def test_lifetime_is_capped(as_user):
    created = as_user("amaya").post("/api/mcp-tokens", json={"name": "long", "days": 100000})
    assert created.status_code == 200
    with connect() as conn:
        days = conn.execute("SELECT extract(day FROM expires_at - now()) FROM api_token").fetchone()[0]
    assert days <= settings.mcp_token_max_days


# ---------------------------------------------------------------- tokens stop working when they should
def test_revoked_expired_and_deactivated_tokens_stop_working(as_user, plain):
    token = make_token(as_user)
    assert call(plain, token["token"], rpc("ping")).status_code == 200
    as_user("amaya").delete(f"/api/mcp-tokens/{token['id']}")
    assert call(plain, token["token"], rpc("ping")).status_code == 401

    expired = make_token(as_user, name="old")
    with connect() as conn:
        conn.execute("UPDATE api_token SET expires_at = now() - interval '1 second' WHERE id = %s", (expired["id"],))
    assert call(plain, expired["token"], rpc("ping")).status_code == 401

    live = make_token(as_user, name="live")
    with connect() as conn:
        conn.execute("UPDATE app_user SET active = false WHERE username = 'amaya'")
    assert call(plain, live["token"], rpc("ping")).status_code == 401


def test_losing_the_ai_page_takes_the_token_with_it(as_user, plain, token):
    assert call(plain, token, rpc("ping")).status_code == 200
    with connect() as conn:
        conn.execute("UPDATE app_user SET role = 'team_member' WHERE username = 'amaya'")
    assert call(plain, token, rpc("ping")).status_code == 401


# ---------------------------------------------------------------- the protocol
def test_handshake_and_tool_list(plain, token):
    init = call(plain, token, rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                 "clientInfo": {"name": "t", "version": "1"}})).json()["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert call(plain, token, rpc("initialize", {"protocolVersion": "1999-01-01"})).json()["result"]["protocolVersion"] == "2025-11-25"
    assert call(plain, token, rpc("notifications/initialized", id_=None)).status_code == 202
    tools = call(plain, token, rpc("tools/list")).json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"get_overview", "count_tickets", "search_tickets", "get_ticket",
                                          "get_ticket_history", "list_values", "find_similar_tickets"}
    assert all(t["annotations"]["readOnlyHint"] and t["inputSchema"]["type"] == "object" for t in tools)


def test_bad_requests_get_clear_errors(plain, token):
    assert call(plain, token, rpc("no/such/method")).json()["error"]["code"] == -32601
    assert call(plain, token, rpc("tools/call", {"name": "drop_tables"})).json()["error"]["code"] == -32602
    assert call(plain, token, [rpc("ping")]).status_code == 400  # batches are refused
    assert plain.post(URL, content=b"{not json", headers={"Authorization": f"Bearer {token}"}).status_code == 400
    assert call(plain, token, {"hello": "world"}).json()["error"]["code"] == -32600
    assert plain.post(URL, content=b"x" * 70000, headers={"Authorization": f"Bearer {token}"}).status_code == 413


# ---------------------------------------------------------------- what the tools return
def test_tools_answer_questions_about_the_tickets(plain, token):
    data, error = tool(plain, token, "get_overview")
    assert not error and data
    data, error = tool(plain, token, "get_ticket", {"number": "INC1000001"})
    assert not error and "INC1000001" in json.dumps(data)
    data, error = tool(plain, token, "count_tickets", {"group_by": "priority"})
    assert not error


def test_a_tool_problem_is_reported_not_crashed(plain, token):
    data, error = tool(plain, token, "get_ticket", {"number": "INC9999999"})
    assert error and "error" in data
    data, error = tool(plain, token, "search_tickets", {"limit": "many"})
    assert error


def test_the_same_visibility_rules_apply_as_in_the_app(plain, token, monkeypatch):
    from app import access
    assert tool(plain, token, "get_ticket", {"number": "INC1000001"})[1] is False
    monkeypatch.setattr(access, "CAN_SEE_HIGH_PRIORITY", {"admin"})  # project managers lose P1/P2
    data, error = tool(plain, token, "get_ticket", {"number": "INC1000001"})
    assert error
    listed, _ = tool(plain, token, "search_tickets", {"limit": 25})
    assert "INC1000001" not in json.dumps(listed) and "INC1000004" not in json.dumps(listed)


def test_tools_cannot_change_anything(plain, token):
    with connect() as conn:
        before = conn.execute("SELECT count(*) FROM incident").fetchone()[0]
    for name in ("delete_ticket", "update_ticket", "run_sql"):
        assert call(plain, token, rpc("tools/call", {"name": name, "arguments": {"sql": "DELETE FROM incident"}})
                    ).json()["error"]["code"] == -32602
    tool(plain, token, "search_tickets", {"text": "'; DROP TABLE incident; --"})
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] == before


# ---------------------------------------------------------------- limits and the record
def test_calls_per_minute_are_capped(plain, token, monkeypatch):
    monkeypatch.setattr(mcp_server, "_calls", mcp_server.FailureLimiter(3, 60))
    codes = [call(plain, token, rpc("ping")).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_every_call_and_every_token_change_is_in_the_audit_log(as_user, plain):
    created = make_token(as_user)
    tool(plain, created["token"], "get_ticket", {"number": "INC1000002"})
    as_user("amaya").delete(f"/api/mcp-tokens/{created['id']}")
    with connect() as conn:
        rows = conn.execute("SELECT action, detail FROM app_audit_log ORDER BY id").fetchall()
    actions = [r[0] for r in rows]
    assert actions == ["mcp_token_created", "mcp_tool_call", "mcp_token_revoked"]
    detail = rows[1][1]
    assert detail["tool"] == "get_ticket" and detail["arguments"] == {"number": "INC1000002"}
    assert created["token"] not in json.dumps(rows) and mcp_tokens.fingerprint(created["token"]) not in json.dumps(rows)
