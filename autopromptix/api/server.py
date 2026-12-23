"""HTTP and Socket.IO servers.

``create_app`` builds the one application behind both servers: the API server
serves it as it is, the dashboard server adds the web interface.
"""

import ipaddress
import logging
import math
import socket
import threading
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_socketio import ConnectionRefusedError, SocketIO, emit, join_room
from werkzeug.exceptions import HTTPException
from werkzeug.serving import WSGIRequestHandler, make_server
from werkzeug.wrappers import Response

from .. import config
from ..core import (
    accounts,
    call_watcher,
    get_provider,
    get_test_registry,
    prompt_improver,
    storage,
    test_data_manager,
    test_runner,
    webhooks,
)
from ..core.accounts import UnknownUserError, allows
from ..core.backends import DuplicateError
from ..core.prompt_optimizer import PromptOptimizer, build_request, optimize_many
from ..core.runtime import run_sync
from ..core.test_data_pool import CASE_GROUPS, TestDataPool
from ..core.test_runner import BASELINE
from ..core.values import is_number, to_json
from ..version import __version__
from . import (  # noqa: F401  (they add their endpoints)
    analysis,
    integrations,
    monitoring,
    team,
)
from .common import (
    API_VERSION,
    api,
    body,
    deprecated,
    describe_provider,
    integer,
    now,
    plain,
    record,
    request_token,
)

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Functions ------------------------------------------------------------------


def _describe_function(function_id: str) -> dict[str, Any]:
    entry = get_test_registry().get(function_id)
    module, _, name = function_id.rpartition(".")
    metadata = entry["metadata"] if entry else {}
    try:
        pool = test_data_manager.load_pool(metadata.get("test_data_pool") or name)
    except ValueError:
        pool = None
    return {
        "id": function_id,
        "name": name,
        "module": module,
        # False: known from recorded activity, but not loaded in this process.
        "registered": entry is not None,
        "metadata": plain(metadata),
        "stats": storage.get_function_stats(function_id),
        "has_test_pool": pool is not None,
        "test_pool_info": {"total_cases": pool.total_cases, "description": pool.description}
        if pool
        else None,
    }


def _known_functions() -> list[str]:
    return sorted({*get_test_registry(), *storage.get_all_functions()})


def _require_function(function_id: str, registered: bool = False):
    if registered and function_id not in get_test_registry():
        abort(
            404,
            f"{function_id} is not loaded in this server. Start it with: "
            "autopromptix serve --load your_module.py",
        )
    if function_id not in _known_functions():
        abort(404, f"Function not found: {function_id}")


@api.get("/functions")
def list_functions():
    functions = [_describe_function(function_id) for function_id in _known_functions()]
    return jsonify({"functions": functions, "total": len(functions)})


@api.get("/functions/<function_id>")
def get_function(function_id):
    _require_function(function_id)
    registered = function_id in get_test_registry()
    return jsonify(
        {
            **_describe_function(function_id),
            "current_prompt": test_runner.current_prompt(function_id) if registered else None,
            "performance": test_runner.get_function_performance(function_id),
            "runs": storage.get_runs(function_id),
            "improvements": storage.get_prompt_improvements(function_id),
        }
    )


@api.post("/functions/<function_id>/test")
def test_function(function_id):
    _require_function(function_id, registered=True)
    data = body(required=False)
    allowed = {"max_iterations": int, "target_score": (int, float), "auto_improve": bool,
               "test_cases": list, "concurrency": int, "repeat": int}  # fmt: skip
    for name, value in data.items():
        if name not in allowed:
            abort(400, f"Unknown setting: {name}")
        if not isinstance(value, allowed[name]) or (
            isinstance(value, bool) and allowed[name] is not bool
        ):
            abort(400, f"{name} has the wrong type")
    record("run.started", function_id)
    return jsonify(plain(test_runner.run(function_id, **data).to_dict()))


@api.post("/functions/<function_id>/improve")
def improve_function(function_id):
    """Propose a better prompt without running the function."""
    _require_function(function_id, registered=True)
    data = body(required=False)
    prompt = data.get("prompt") or test_runner.current_prompt(function_id)
    if not isinstance(prompt, str):
        abort(400, "No prompt was found in the function. Send one as 'prompt'.")

    # Learn from the newest run, as far as it tested this same prompt.
    results = []
    run = storage.get_latest_run(function_id)
    if run and run["initial_prompt"] == prompt:
        results = [r for r in run["results"] if r["prompt_version"] == BASELINE]
    improvement = prompt_improver.improve_prompt(
        function_id,
        prompt,
        results,
        data.get("improvement_type", "auto"),
        provider_type=get_test_registry()[function_id]["metadata"].get("client"),
    )
    return jsonify(
        {
            "original_prompt": prompt,
            "improved_prompt": improvement.improved_prompt,
            "changed": improvement.changed,
            "reason": improvement.improvement_reason,
            "confidence": improvement.confidence_score,
            "method": improvement.method,
            "analysis": vars(prompt_improver.analyze_prompt(prompt)),
        }
    )


@api.post("/improve/<function_id>")
@deprecated(datetime(2026, 12, 1, tzinfo=timezone.utc), "/functions/{function_id}/improve")
def improve_function_v0(function_id):
    return improve_function(function_id)


# Results --------------------------------------------------------------------


@api.get("/results")
def list_results():
    function_id = request.args.get("function_id")
    page, limit = integer("page", 1, 10**6), integer("limit", 20, 200)
    total = storage.count_test_results(function_id)
    return jsonify(
        {
            "results": storage.get_test_results(function_id, limit, (page - 1) * limit),
            "pagination": {
                "page": page,
                "limit": limit,
                "total": total,
                "pages": math.ceil(total / limit),
            },
        }
    )


@api.get("/runs/<run_id>")
def get_run(run_id):
    run = storage.get_run(run_id)
    if run is None:
        abort(404, "Test run not found")
    return jsonify(run)


@api.get("/analytics/summary")
def analytics_summary():
    functions = [
        {"id": function_id, **test_runner.get_function_performance(function_id)}
        for function_id in _known_functions()
    ]
    return jsonify(
        {**storage.get_summary(), "functions": functions, "recent_runs": storage.get_runs(limit=20)}
    )


@api.get("/stats")
def get_stats():
    pools = test_data_manager.list_pools()
    return jsonify(
        {
            "total_functions": len(_known_functions()),
            "total_test_pools": len(pools),
            "total_test_cases": sum(test_data_manager.load_pool(p).total_cases for p in pools),
            **storage.get_summary(),
            **describe_provider(),
            "system_status": "running",
        }
    )


# Test data pools ------------------------------------------------------------


def _require_pool(name: str) -> TestDataPool:
    pool = test_data_manager.load_pool(name)
    if pool is None:
        abort(404, "Test data pool not found")
    return pool


def _describe_pool(pool: TestDataPool) -> dict[str, Any]:
    return {
        "name": pool.name,
        "description": pool.description,
        "category": pool.category,
        "stats": test_data_manager.get_statistics(pool.name),
    }


def _add_case(pool: TestDataPool, data: Any):
    if not isinstance(data, dict) or "input" not in data:
        raise ValueError("Every test case must be an object with an 'input'")
    weight = data.get("weight", 1.0)
    if not is_number(weight):
        raise ValueError("weight must be a number")
    return pool.add_test_case(
        data["input"],
        # An empty field in the web form means that nothing is expected.
        None if data.get("expected_output") == "" else data.get("expected_output"),
        data.get("description") or "",
        weight,
        data.get("tags") or [],
        data.get("id"),
        data.get("type", "test_cases"),
    )


@api.get("/test-pools")
def list_pools():
    pools = [_describe_pool(_require_pool(name)) for name in test_data_manager.list_pools()]
    return jsonify({"pools": pools, "total": len(pools)})


@api.get("/test-pools/<name>")
def get_pool(name):
    pool = _require_pool(name)
    return jsonify(
        {
            **_describe_pool(pool),
            "test_cases": [
                {**vars(case), "type": group}
                for group in CASE_GROUPS
                for case in getattr(pool, group)
            ],
        }
    )


@api.post("/test-pools")
def create_pool():
    data = body()
    name = data.get("name")
    if not name:
        abort(400, "Pool name is required")
    if test_data_manager.load_pool(name):
        abort(409, "Test data pool already exists")
    cases = data.get("test_cases") or []
    if not isinstance(cases, list):
        abort(400, "test_cases must be a list")
    pool = TestDataPool(name, data.get("description") or "", data.get("category") or "general")
    for case in cases:
        _add_case(pool, case)
    test_data_manager.create_pool(pool)
    record("pool.created", name)
    return jsonify({"message": "Test data pool created", "pool": _describe_pool(pool)}), 201


@api.post("/test-pools/<name>/cases")
def add_pool_case(name):
    pool = _require_pool(name)
    case = _add_case(pool, body())
    test_data_manager.create_pool(pool)
    record("pool.changed", name, "case added")
    return jsonify(vars(case)), 201


@api.delete("/test-pools/<name>")
def delete_pool(name):
    if not test_data_manager.delete_pool(name):
        abort(404, "Test data pool not found")
    record("pool.deleted", name)
    return jsonify({"message": "Test data pool deleted", "pool_name": name})


# Prompt optimization --------------------------------------------------------

EXAMPLES = [
    {
        "title": "Customer apology email",
        "description": "Turn a vague request into a specific prompt",
        "data": {
            "user_input": "Write an apology email to customer",
            "expected_output": "Professional apology email with reason, solution, and prevention "
            "measures",
            "product_name": "CustomerService",
            "exclude_keywords": ["never", "impossible", "cannot"],
            "custom_mutators": [
                "Use empathetic and professional tone",
                "Include specific timeline and action items",
            ],
        },
    },
    {
        "title": "Project plan",
        "description": "Turn a simple request into a detailed, actionable prompt",
        "data": {
            "user_input": "Create project plan",
            "expected_output": "Comprehensive project plan with objectives, timeline, resources, "
            "and milestones",
            "product_name": "ProjectManager",
            "exclude_keywords": ["maybe", "perhaps", "might"],
            "custom_mutators": [
                "Include specific deliverables and deadlines",
                "Add risk assessment and mitigation strategies",
            ],
        },
    },
    {
        "title": "Technical documentation",
        "description": "Turn a basic request into structured technical documentation",
        "data": {
            "user_input": "Write API documentation",
            "expected_output": "Developer-friendly API docs with authentication, endpoints, and "
            "examples",
            "product_name": "API",
            "exclude_keywords": ["complex", "difficult"],
            "custom_mutators": [
                "Include step-by-step examples",
                "Add error handling and best practices",
            ],
        },
    },
]

_OPTIMIZATION_FIELDS = (
    "user_input", "expected_output", "product_name", "exclude_keywords", "custom_mutators",
    "evaluation_weights",
)  # fmt: skip


def _announce(result: dict[str, Any]):
    data = {name: result[name] for name in ("best_prompt", "best_score", "score_improvement")}
    webhooks.send("optimization.completed", result["message"], data)


# Few enough to answer before a proxy gives up waiting.
MAX_BATCH = 20


def _optimization_request(data: Any):
    if not isinstance(data, dict):
        raise ValueError("The request must be a JSON object")
    # Other fields, such as the title of an example, are ignored.
    return build_request(**{"user_input": "", **{f: data.get(f) for f in _OPTIMIZATION_FIELDS}})


@api.post("/prompt-optimization/optimize")
def optimize():
    optimization = _optimization_request(body())
    try:
        result = run_sync(PromptOptimizer().optimize(optimization))
    except RuntimeError as error:
        # The LLM calls failed. The message says why, for example a wrong key.
        abort(502, str(error))
    _announce(result)
    return jsonify(result)


@api.post("/prompt-optimization/batch")
def optimize_batch():
    """Several requests at once. A failed one has an ``error`` in place of its result."""
    requests = body().get("requests")
    if not isinstance(requests, list) or len(requests) > MAX_BATCH:
        abort(400, f"requests must be a list of at most {MAX_BATCH} requests")
    return jsonify({"results": run_sync(optimize_many(requests))})


@api.get("/prompt-optimization/examples")
def optimization_examples():
    return jsonify({"examples": EXAMPLES})


@api.get("/prompt-optimization/status")
def optimization_status():
    return jsonify(
        {
            "status": "active",
            "version": __version__,
            **describe_provider(),
            "model": getattr(get_provider(), "model", None),
        }
    )


# Application ----------------------------------------------------------------


class _HostCheck:
    """Refuses requests for host names that are not this server's.

    A website can point its own name at this computer (DNS rebinding). The
    browser then takes this server for a part of that website and lets the
    website read everything. The name in the Host header gives it away.
    IP addresses are safe: they cannot be pointed anywhere else.
    """

    def __init__(self, wsgi_app, names: set[str]):
        self._wsgi_app = wsgi_app
        self._names = names

    def __call__(self, environ, start_response):
        host = environ.get("HTTP_HOST")
        # Browsers always send the header. Simple health checks may not.
        if host is None or self._is_allowed(host):
            return self._wsgi_app(environ, start_response)
        message = (
            "This host name is not allowed. If it is yours, add it to AUTOPROMPTIX_ALLOWED_HOSTS."
        )
        response = Response(to_json({"error": message}), 403, mimetype="application/json")
        return response(environ, start_response)

    def _is_allowed(self, host: str) -> bool:
        if "*" in self._names:
            return True
        try:
            name = urlsplit(f"//{host}").hostname
            if not name or name in self._names:
                return bool(name)
            ipaddress.ip_address(name)
            return True
        except ValueError:
            return False


def _same_host(origin: Optional[str], environ: dict[str, Any]) -> bool:
    return bool(origin) and urlsplit(origin).netloc == environ.get("HTTP_HOST")


# The Socket.IO servers of this process. Open dashboards hear from them about events.
_sockets: "weakref.WeakSet[SocketIO]" = weakref.WeakSet()


@webhooks.add_listener
def _tell_dashboards(event: str, text: str, data: dict[str, Any]):
    for socketio in list(_sockets):
        socketio.emit("event", {"event": event, "text": text, "data": data})


# The connections that asked for calls. Everybody else is spared them.
_CALLS_ROOM = "calls"


@call_watcher.add_listener
def _show_calls(calls: list[dict[str, Any]], missed: bool):
    for socketio in list(_sockets):
        socketio.emit("calls", {"calls": calls, "missed": missed}, to=_CALLS_ROOM)


def _register_socket_handlers(socketio: SocketIO):
    sessions: dict[str, threading.Event] = {}
    lock = threading.Lock()

    def cancel(sid: str) -> bool:
        with lock:
            stop_event = sessions.pop(sid, None)
        if stop_event:
            stop_event.set()
        return stop_event is not None

    @socketio.on("connect")
    def on_connect():
        # The browser sends its session, a script its token, with the first request.
        if accounts.login_required() and not accounts.authenticate(request_token()):
            raise ConnectionRefusedError("Log in first")
        emit("connected", {"message": "Connected to AutoPromptix"})

    @socketio.on("disconnect")
    def on_disconnect(*_):
        cancel(request.sid)

    @socketio.on("watch_calls")
    def on_watch_calls(*_):
        join_room(_CALLS_ROOM)

    @socketio.on("stop_optimization")
    def on_stop(*_):
        cancel(request.sid)

    @socketio.on("start_optimization")
    def on_start(data=None):
        sid = request.sid

        def send(name: str, payload: dict[str, Any]):
            socketio.emit(name, {**payload, "timestamp": now()}, to=sid)

        # Again, since the user can have lost the right after connecting.
        user = accounts.authenticate(request_token())
        if accounts.login_required() and not (user and allows(user["role"], "member")):
            send("optimization_error", {"error": "This needs the role member"})
            return
        try:
            optimization = _optimization_request(data)
        except ValueError as error:
            send("optimization_error", {"error": str(error)})
            return

        cancel(sid)  # One optimization per client.
        stop_event = threading.Event()
        with lock:
            sessions[sid] = stop_event

        async def forward():
            async for update in PromptOptimizer().stream(optimization, stop_event):
                if update["type"] == "stopped":
                    send("optimization_stopped", update["data"])
                    return
                send("optimization_update", update)
                if update["type"] == "final_results":
                    _announce(update["data"])
            send("optimization_complete", {"message": "Optimization completed"})

        def work():
            try:
                run_sync(forward())
            except Exception as error:
                logger.exception("Optimization failed")
                send("optimization_error", {"error": str(error)})
            finally:
                with lock:
                    if sessions.get(sid) is stop_event:
                        del sessions[sid]

        socketio.start_background_task(work)


def create_app(serve_dashboard: bool = False, host: Optional[str] = None) -> Flask:
    """Build the application. The Socket.IO server is in ``app.extensions['socketio']``.

    ``host`` is the address the server listens on, if it is not the configured one.
    """
    app = Flask(__name__, static_folder=None)
    app.json.ensure_ascii = False
    CORS(app, origins=config.cors_origins())
    # /api is the current version. Clients that must not break use the numbered address.
    app.register_blueprint(api, url_prefix="/api")
    app.register_blueprint(api, url_prefix=f"/api/v{API_VERSION}", name=f"api_v{API_VERSION}")

    @app.get("/health")
    def health():
        return jsonify({"status": "healthy", "timestamp": now()})

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify({"error": error.description}), error.code

    @app.errorhandler(UnknownUserError)
    def unknown_user(error):
        return jsonify({"error": str(error)}), 404

    @app.errorhandler(DuplicateError)
    def duplicate(error):
        return jsonify({"error": str(error)}), 409

    @app.errorhandler(ValueError)
    def invalid_value(error):
        return jsonify({"error": str(error)}), 400

    @app.errorhandler(Exception)
    def unexpected_error(error):
        logger.exception("Request failed")
        return jsonify({"error": "Internal server error. See the server log."}), 500

    if serve_dashboard:

        @app.get("/", defaults={"path": ""})
        @app.get("/<path:path>")
        def dashboard(path):
            if path.startswith("api/"):
                abort(404, "No such endpoint")
            if not (STATIC_DIR / "index.html").is_file():
                return (
                    "<h1>The dashboard is not built</h1><p>Run <code>npm ci</code> and "
                    "<code>npm run build</code> in <code>dashboard/frontend</code>, then reload. "
                    'The API already works: <a href="/api/stats">/api/stats</a></p>',
                    503,
                )
            # Client-side routes such as /functions all load the same page.
            name = path if path and (STATIC_DIR / path).is_file() else "index.html"
            return send_from_directory(STATIC_DIR, name)

    else:

        @app.get("/")
        def index():
            rules = sorted(
                f"{method} {rule.rule}"
                for rule in app.url_map.iter_rules()
                if not rule.rule.startswith(f"/api/v{API_VERSION}/")
                for method in rule.methods - {"HEAD", "OPTIONS"}
            )
            return jsonify(
                {"message": "AutoPromptix API", "version": __version__, "endpoints": rules}
            )

    origins = config.cors_origins()
    socketio = SocketIO(
        app,
        async_mode="threading",
        cors_allowed_origins=lambda origin, environ: (
            "*" in origins or origin in origins or _same_host(origin, environ)
        ),
    )
    _register_socket_handlers(socketio)
    _sockets.add(socketio)
    # Outermost, so that it also covers Socket.IO.
    names = {"localhost", (host or config.host()).lower(), *config.allowed_hosts()}
    app.wsgi_app = _HostCheck(app.wsgi_app, names)
    return app


class _RequestHandler(WSGIRequestHandler):
    """Keeps the access log out of the console. Errors are logged separately."""

    def log(self, type, message, *args):
        logger.debug(message, *args)


class Server:
    """Serves an application from a background thread."""

    serve_dashboard = False

    def __init__(self, host: Optional[str] = None, port: Optional[int] = None):
        self.host = host or config.host()
        self.port = port if port is not None else self.default_port()
        self.app = create_app(self.serve_dashboard, self.host)
        self._server = None
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def default_port() -> int:
        return config.api_port()

    @property
    def local_host(self) -> str:
        """The address at which this computer itself reaches the server."""
        return "127.0.0.1" if self.host == "0.0.0.0" else self.host

    def start(self):
        """Start serving. Raises OSError when the port is taken."""
        if self._server:
            return
        self._check_port()
        self._server = make_server(
            self.host, self.port, self.app, threaded=True, request_handler=_RequestHandler
        )
        self.port = self._server.server_port
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        call_watcher.start()

    def _check_port(self):
        """Windows lets two servers share a port, so look for a running one first."""
        if not self.port:
            return
        try:
            socket.create_connection((self.local_host, self.port), timeout=1).close()
        except OSError:
            return
        raise OSError(f"Port {self.port} is already in use. Choose another one.")

    def stop(self):
        if not self._server:
            return
        call_watcher.stop()
        self._server.shutdown()
        self._thread.join(timeout=5)
        self._server.server_close()
        self._server = self._thread = None


class APIServer(Server):
    """The API on port 8000."""


class DashboardServer(Server):
    """The web interface, together with the API it uses, on port 8001."""

    serve_dashboard = True

    @staticmethod
    def default_port() -> int:
        return config.dashboard_port()
