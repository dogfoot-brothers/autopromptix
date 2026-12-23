"""Login, roles and teamwork, over the API, the socket and the command line."""

import io

import pytest
import socketio

from autopromptix.api import DashboardServer, create_app
from autopromptix.api import team
from autopromptix.cli import main
from autopromptix.core import accounts, storage
from autopromptix.core import test as register
from autopromptix.core.accounts import SESSION_LIFETIME
from autopromptix.core.storage import timestamp

PASSWORD = "correct horse"


@pytest.fixture(autouse=True)
def no_earlier_attempts():
    team.attempts = team._Attempts()


@pytest.fixture
def users():
    for name, role in (("ann", "admin"), ("max", "member"), ("vic", "viewer")):
        accounts.add_user(name, PASSWORD, role)


def client_of(name=None, password=PASSWORD):
    client = create_app().test_client()
    if name:
        body = {"username": name, "password": password}
        assert client.post("/api/auth/login", json=body).status_code == 200
    return client


@pytest.fixture
def function_id():
    @register(test_cases=[("q", "q")])
    def echo(text):
        return text

    return echo._autopromptix_id


def test_nothing_changes_without_users(function_id):
    client = client_of()
    assert client.get("/api/auth/me").json == {"login_required": False, "user": None}
    assert client.post(f"/api/functions/{function_id}/test", json={}).status_code == 200
    # But nobody can become the first admin over the network.
    body = {"username": "evil", "password": PASSWORD, "role": "admin"}
    response = client.post("/api/users", json=body)
    assert response.status_code == 403 and "autopromptix user add" in response.json["error"]
    assert client.get("/api/auth/tokens").status_code == 403


def test_a_server_can_require_login_before_the_first_user(monkeypatch):
    monkeypatch.setenv("AUTOPROMPTIX_AUTH", "required")
    assert client_of().get("/api/stats").status_code == 401
    assert client_of().get("/health").status_code == 200


def test_every_endpoint_but_the_login_is_closed(users):
    app = create_app()
    client = app.test_client()
    open_paths = {"/auth/me", "/auth/login", "/auth/logout", "/openapi.json"}
    checked = 0
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        path = rule.rule.removeprefix("/api").removeprefix("/v1")
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            url = rule.rule.replace("<int:", "<").replace("<", "").replace(">", "")
            # Numbers in the path have to look like numbers.
            for name in ("token_id", "webhook_id", "budget_id", "alert_id", "number"):
                url = url.replace(name, "1")
            status = client.open(url, method=method, json={}).status_code
            assert (status == 401) == (path not in open_paths), rule
            checked += 1
    assert checked > 40


def test_login_and_logout(users):
    client = client_of()
    for body in (
        {"username": "ann", "password": "wrong"},
        {"username": "nobody", "password": PASSWORD},
        {"username": ["ann"], "password": 1},
    ):
        assert client.post("/api/auth/login", json=body).status_code == 401
    assert client.get("/api/stats").status_code == 401

    response = client.post("/api/auth/login", json={"username": "ann", "password": PASSWORD})
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie and "Secure" not in cookie
    assert "hash" not in response.text
    assert client.get("/api/auth/me").json["user"]["role"] == "admin"
    assert client.get("/api/stats").status_code == 200

    session = client.get_cookie("autopromptix_session").value
    client.post("/api/auth/logout", json={})
    assert client.get("/api/stats").status_code == 401
    # The session itself has ended, not only the browser's copy.
    assert accounts.authenticate(session) is None


def test_the_cookie_is_secure_behind_https(users):
    response = create_app().test_client().post(
        "/api/auth/login",
        json={"username": "ann", "password": PASSWORD},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert "Secure" in response.headers["Set-Cookie"]


def test_guessing_is_slowed_down(users, monkeypatch):
    client = client_of()
    wrong = {"username": "ann", "password": "wrong"}
    monkeypatch.setattr(accounts, "check_password", lambda name, password: password == PASSWORD)
    codes = [client.post("/api/auth/login", json=wrong).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    # Even the right one has to wait now, other users do not.
    assert client.post("/api/auth/login", json={**wrong, "password": PASSWORD}).status_code == 429
    assert client.post("/api/auth/login", json={**wrong, "username": "max"}).status_code == 401
    now = team.time.monotonic()
    monkeypatch.setattr(team.time, "monotonic", lambda: now + 15 * 60 + 1)
    assert client.post("/api/auth/login", json={**wrong, "password": PASSWORD}).status_code == 200


def test_roles(users, function_id):
    viewer, member, admin = client_of("vic"), client_of("max"), client_of("ann")
    run = f"/api/functions/{function_id}/test"
    assert viewer.get("/api/functions").status_code == 200
    response = viewer.post(run, json={})
    assert response.status_code == 403 and "member" in response.json["error"]
    assert member.post(run, json={}).status_code == 200
    assert member.get("/api/users").status_code == 403
    assert [u["username"] for u in admin.get("/api/users").json["users"]] == ["ann", "max", "vic"]


def test_managing_users(users):
    admin, member = client_of("ann"), client_of("max")
    new = {"username": "new", "password": PASSWORD}
    assert admin.post("/api/users", json=new).json["role"] == "member"
    assert admin.post("/api/users", json=new).status_code == 409
    for bad in (
        {**new, "username": "a b"}, {**new, "username": None},
        {**new, "username": "x", "role": "x"}, {"username": "x", "password": "short"},
    ):  # fmt: skip
        assert admin.post("/api/users", json=bad).status_code == 400

    # Changes apply at once, also to sessions that are open.
    assert admin.patch("/api/users/max", json={"role": "viewer"}).status_code == 200
    assert member.post("/api/test-pools", json={"name": "p"}).status_code == 403
    assert admin.patch("/api/users/max", json={"password": "another password"}).status_code == 200
    assert member.get("/api/stats").status_code == 401
    assert client_of("max", "another password").get("/api/stats").status_code == 200

    assert admin.delete("/api/users/max").status_code == 200
    assert admin.delete("/api/users/max").status_code == 404
    assert admin.patch("/api/users/vic", json={"name": "x"}).status_code == 400
    # Without an admin nobody could manage the others, without users login would be off.
    assert admin.delete("/api/users/ann").status_code == 400
    assert admin.patch("/api/users/ann", json={"role": "member"}).status_code == 400
    assert [a["action"] for a in admin.get("/api/activity?limit=2").json["activity"]] == [
        "user.removed",
        "user.changed",
    ]


def test_changing_the_own_password(users):
    client = client_of("vic")
    url = "/api/auth/password"
    body = {"current_password": "wrong", "new_password": "a new password"}
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json={**body, "current_password": PASSWORD}).status_code == 200
    assert client.get("/api/stats").status_code == 401
    client_of("vic", "a new password")


def test_api_tokens(users):
    client = client_of("vic")
    assert client.post("/api/auth/tokens", json={"name": " "}).status_code == 400
    created = client.post("/api/auth/tokens", json={"name": "ci"})
    token = created.json["token"]
    assert created.status_code == 201 and token.startswith("apx_")
    assert "token" not in client.get("/api/auth/tokens").json["tokens"][0]
    assert token not in str(storage.get_tokens())

    script, headers = client_of(), {"Authorization": f"Bearer {token}"}
    assert script.get("/api/stats", headers=headers).status_code == 200
    # It can do what its user can, and no more.
    assert script.post("/api/test-pools", json={"name": "p"}, headers=headers).status_code == 403
    assert script.get("/api/stats", headers={"Authorization": "Bearer x"}).status_code == 401

    # Others cannot delete it.
    url = f"/api/auth/tokens/{created.json['id']}"
    assert client_of("ann").delete(url).status_code == 404
    assert client.delete(url).status_code == 200
    assert script.get("/api/stats", headers=headers).status_code == 401


def test_sessions_end(users):
    token = accounts.create_session("ann")
    api_token = accounts.create_api_token("ann", "ci")
    old = timestamp(SESSION_LIFETIME * 2)
    storage.backend.update("tokens", {}, {"timestamp": old})
    assert accounts.authenticate(token) is None
    assert accounts.authenticate(api_token)
    accounts.create_session("ann")  # Also removes the old one.
    assert len(storage.get_tokens(kind="session")) == 1


def test_comments_and_activity(users, function_id):
    member = client_of("max")
    run_id = member.post(f"/api/functions/{function_id}/test", json={}).json["run_id"]
    url = f"/api/runs/{run_id}/comments"
    assert member.post(url, json={"text": " Good. "}).status_code == 201
    client_of("ann").post(url, json={"text": "Yes."})
    comments = client_of("vic").get(url).json["comments"]
    assert [(c["username"], c["text"]) for c in comments] == [("max", "Good."), ("ann", "Yes.")]
    for bad in ({"text": ""}, {"text": 1}, {"text": "x" * 10_001}):
        assert member.post(url, json=bad).status_code == 400
    assert member.post("/api/runs/unknown/comments", json={"text": "x"}).status_code == 404
    activity = member.get("/api/activity").json["activity"]
    assert (activity[-1]["username"], activity[-1]["action"]) == ("max", "run.started")


def test_the_socket_needs_a_login(users):
    server = DashboardServer(port=0)
    server.start()

    def connect(user=None):
        headers = {}
        if user:
            headers["Authorization"] = f"Bearer {accounts.create_api_token(user, 'socket')}"
        client = socketio.SimpleClient()
        client.connect(f"http://127.0.0.1:{server.port}", headers=headers, wait_timeout=10)
        return client

    try:
        with pytest.raises(socketio.exceptions.ConnectionError):
            connect()
        for user, answer in (("vic", "optimization_error"), ("max", "optimization_update")):
            client = connect(user)
            assert client.receive(timeout=10)[0] == "connected"
            client.emit("start_optimization", {"user_input": "Write a plan"})
            assert client.receive(timeout=10)[0] == answer
            client.disconnect()
    finally:
        server.stop()


def test_versions_and_deprecation(function_id):
    client = client_of()
    response = client.get("/api/v1/stats")
    assert response.status_code == 200 and response.headers["API-Version"] == "1"
    assert client.get("/api/v2/stats").status_code == 404
    new = client.post(f"/api/v1/functions/{function_id}/improve", json={"prompt": "Mine"})
    old = client.post(f"/api/improve/{function_id}", json={"prompt": "Mine"})
    assert new.json == old.json and "Deprecation" not in new.headers
    assert old.headers["Deprecation"].startswith("@")
    assert f"/api/v1/functions/{function_id}/improve" in old.headers["Link"]


# Command line -----------------------------------------------------------------


def run_cli(monkeypatch, capsys, *arguments, stdin=""):
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = main(["user", *arguments])
    out = capsys.readouterr()
    return code, out.err + out.out


def test_user_commands(monkeypatch, capsys):
    def user(*arguments, stdin=""):
        return run_cli(monkeypatch, capsys, *arguments, stdin=stdin)

    code, text = user("add", "max", "--password-stdin", stdin=PASSWORD)
    assert code == 2 and "first user must be an admin" in text
    assert user("add", "ann", "--role", "admin", "--password-stdin", stdin=f"{PASSWORD}\n")[0] == 0
    assert accounts.check_password("ann", PASSWORD)
    assert user("list")[1].split()[:2] == ["ann", "admin"]

    answers = iter([PASSWORD, "different", PASSWORD, PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
    code, text = user("add", "max")
    assert code == 2 and "not the same" in text
    assert user("add", "max")[0] == 0

    token = user("token", "max", "--name", "ci")[1].split()[-1]
    assert accounts.authenticate(token)["username"] == "max"
    assert user("role", "max", "viewer")[0] == 0
    assert accounts.authenticate(token)["role"] == "viewer"
    assert user("password", "max", "--password-stdin", stdin="a new password")[0] == 0
    assert accounts.check_password("max", "a new password")
    assert user("remove", "max")[0] == 0
    assert user("remove", "max")[0] == 2
    assert user("remove", "ann")[0] == 2
