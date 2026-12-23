"""Command line: ``autopromptix serve | test | optimize | pool``."""

import argparse
import getpass
import importlib
import importlib.util
import logging
import signal
import sys
import traceback
from contextlib import contextmanager
from pathlib import Path
from time import sleep as _wait
from typing import Optional

from . import cli_pool, cli_usage, config
from .core import (
    accounts,
    get_provider,
    get_test_registry,
    insights,
    storage,
    test_runner,
    usage,
)
from .core.accounts import ROLES
from .core.budgets import BudgetExceeded
from .core.prompt_optimizer import PromptOptimizer, build_request, optimize_many
from .core.reports import (
    describe_usage,
    pool_label,
    prompt_diff,
    render_reports,
    write_report,
)
from .core.runtime import run_sync
from .core.test_data_pool import PRIORITIES, load_cases
from .core.test_runner import BASELINE, NoMatchingCasesError, better_prompt
from .core.values import to_json
from .version import __version__


def load_target(target: str):
    """Import a Python file or module so that its decorated functions register."""
    path = Path(target)
    if path.suffix != ".py":
        sys.path.insert(0, str(Path.cwd()))
        with _explain_failure(target):
            importlib.import_module(target)
        return
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {target}")
    name = path.stem
    if name in sys.modules:
        raise ImportError(f"Cannot load {target}: a module named '{name}' is already loaded")
    # Let the file import its neighbours, as if it was run directly.
    sys.path.insert(0, str(path.resolve().parent))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        with _explain_failure(target):
            spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise


@contextmanager
def _explain_failure(target: str):
    """Turn anything the user's code raises while it loads into one kind of error."""
    try:
        yield
    except ImportError:
        raise  # Its message says enough.
    except (Exception, SystemExit) as error:
        traceback.print_exception(error)
        raise RuntimeError(f"Cannot load {target}: {type(error).__name__}: {error}") from error


def _load_all(targets: list[str]):
    for target in targets:
        load_target(target)


def serve(args) -> int:
    # Flask is only needed here.
    from .api import APIServer, DashboardServer

    _load_all(args.load)
    servers = []
    if args.mode in ("api", "full"):
        servers.append(("API", APIServer(args.host, args.api_port)))
    if args.mode in ("dashboard", "full"):
        servers.append(("Dashboard", DashboardServer(args.host, args.dashboard_port)))

    # Stop cleanly when a service manager or Docker asks for it.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        for label, server in servers:
            server.start()
            print(f"{label}: http://{server.local_host}:{server.port}")
        provider = get_provider()
        print(f"LLM provider: {provider.name}" + (" (no real LLM)" if provider.is_mock else ""))
        print(f"Functions loaded: {len(get_test_registry())}")
        login = accounts.login_required()
        if args.host not in ("127.0.0.1", "localhost", "::1") and not login:
            print(
                "Warning: there is no login. Everyone who can reach this address can run the "
                "loaded functions and use your API key. Add a user to turn it on: "
                "autopromptix user add NAME --role admin"
            )
        print("Press Ctrl+C to stop", flush=True)
        while True:
            _wait(1)
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        for _, server in servers:
            server.stop()
    return 0


def test(args) -> int:
    """Exit code 0: every function reaches its target. 1: one misses it. 2: one could not run.

    3: a budget ended a run early.
    """
    _load_all(args.targets)
    function_ids = list(get_test_registry())
    if args.function:
        # The full id or its end, such as "function" or "Class.method".
        function_ids = [f for f in function_ids if f".{f}".endswith(f".{args.function}")]
    if not function_ids:
        raise ValueError("No matching functions. Decorate them with @autopromptix.test(...)")

    reports, errors, skipped = [], {}, []
    for function_id in function_ids:
        try:
            report = test_runner.run(
                function_id,
                max_iterations=args.max_iterations,
                target_score=args.fail_under,
                auto_improve=args.improve,
                concurrency=args.concurrency,
                priority=args.priority,
            )
            reports.append(report)
        except NoMatchingCasesError as error:
            skipped.append(str(error))
        except Exception as error:  # The other functions still get their turn.
            errors[function_id] = str(error) or type(error).__name__

    for text in skipped:
        print(f"SKIP  {text}", file=sys.stderr)
    if skipped and not reports and not errors:
        raise ValueError("Nothing was tested")

    failed = sum(not report.passed for report in reports)
    stopped = any(report.stopped for report in reports)
    exit_code = 2 if errors else cli_usage.OVER_BUDGET if stopped else 1 if failed else 0
    everything = [r.to_dict() for r in reports] + [
        {"function_id": function_id, "passed": False, "error": error}
        for function_id, error in errors.items()
    ]
    for path in args.report:
        write_report(everything, path)
    if args.json:
        print(to_json(everything, indent=2))
        return exit_code

    for report in reports:
        pool = pool_label(report.to_dict())
        print(
            f"{'STOP' if report.incomplete else 'PASS' if report.passed else 'FAIL'}  "
            f"{report.function_id}  "
            f"score {report.initial_score:.2f} (target {report.target_score:.2f}, "
            f"{report.case_count} cases{f', {pool}' if pool else ''})"
        )
        for result in report.results:
            if result.prompt_version == BASELINE and not result.passed:
                print(f"      {result.test_name}: {result.error or f'score {result.score:.2f}'}")
        if report.improved:
            print(f"      Best version found: {report.best_score:.2f}")
            prompt = better_prompt(report.to_dict())
            if prompt:
                print("      Prompt:\n        " + prompt.replace("\n", "\n        "))
            for name, value in report.best_parameters.items():
                print(f"      {name}: {value}")
        used = describe_usage(report.to_dict())
        if used:
            print(f"      Usage: {used}")
        for note in report.notes:
            print(f"      Note: {note}")
    for function_id, error in errors.items():
        print(f"ERROR {function_id}  {error}")
    summary = f"\n{len(reports) - failed} passed, {failed} failed"
    print(summary + (f", {len(errors)} could not run" if errors else ""))
    return exit_code


def report(args) -> int:
    reports = storage.get_run_reports(args.function, args.limit)
    if not reports:
        raise ValueError("There are no recorded test runs")
    if args.output:
        write_report(reports, args.output)
    else:
        print(render_reports(reports, "md"), end="")
    return 0


def show_insights(args) -> int:
    found = insights.find(args.function)
    for insight in found:
        label = "WARNING" if insight["severity"] == "warning" else "INFO   "
        print(f"{label}  {insight['function_id'] or 'all functions'}: {insight['message']}")
    if not found:
        print("Nothing stands out in the recorded runs.")
    return 0


def prompts(args) -> int:
    def version(number: int) -> str:
        found = storage.get_prompt_version(args.function, number)
        if found is None:
            raise ValueError(f"{args.function} has no prompt version {number}")
        return found["prompt"]

    if args.diff:
        print(prompt_diff(*map(version, args.diff)) or "They are the same")
    elif args.show:
        print(version(args.show))
    else:
        for v in storage.get_prompt_versions(args.function):
            score = "not measured" if v["score"] is None else f"score {v['score']:.2f}"
            origin = " ".join(filter(None, [v["source"], v["username"], v["note"]]))
            print(f"{v['version']}  {v['timestamp']}  {score}  {origin}")
    return 0


def optimize_file(args) -> int:
    results = run_sync(optimize_many(load_cases(args.file), args.concurrency))
    stopped = any(result.get("stopped") for result in results)
    failed = any("error" in result and not result.get("stopped") for result in results)
    exit_code = 2 if failed else cli_usage.OVER_BUDGET if stopped else 0
    if args.json:
        print(to_json(results, indent=2))
        return exit_code
    for number, result in enumerate(results, 1):
        print(f"--- {number}: {result.get('error') or result['message']}")
        if "error" not in result:
            print(result["best_prompt"])
    return exit_code


def optimize(args) -> int:
    if args.file:
        return optimize_file(args)
    if not args.request:
        raise ValueError("Give a request, or a file with --file")
    request = build_request(
        args.request, args.expected, args.product, args.exclude, args.require
    )

    def show(message: str):
        print(message, file=sys.stderr)

    result = run_sync(PromptOptimizer().optimize(request, None if args.json else show))
    exit_code = cli_usage.OVER_BUDGET if result["stopped"] else 0
    if args.json:
        print(to_json(result, indent=2))
        return exit_code
    if result["is_mock"]:
        print("Warning: mock provider: the scores mean nothing. Set an API key.", file=sys.stderr)
    print(f"\n{result['message']}\n\n{result['best_prompt']}")
    return exit_code


def _read_password(args) -> str:
    # Not as an argument: those are visible to other users and stay in the history.
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("Password: ")
    if getpass.getpass("Again: ") != password:
        raise ValueError("The two passwords are not the same")
    return password


def user_add(args) -> int:
    user = accounts.add_user(args.name, _read_password(args), args.role)
    print(f"Added {user['username']} ({user['role']}). Login is on.")
    return 0


def user_list(args) -> int:
    for user in accounts.list_users():
        print(f"{user['username']}  {user['role']}  since {user['created']} UTC")
    return 0


def user_role(args) -> int:
    accounts.set_role(args.name, args.role)
    print(f"{args.name} is now {args.role}")
    return 0


def user_password(args) -> int:
    accounts.set_password(args.name, _read_password(args))
    print(f"Changed the password of {args.name}")
    return 0


def user_remove(args) -> int:
    accounts.remove_user(args.name)
    print(f"Removed {args.name}")
    return 0


def user_token(args) -> int:
    print("Keep this token, it is not shown again:", file=sys.stderr)
    print(accounts.create_api_token(args.name, args.token_name))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autopromptix", description="Automated testing and improvement of AI prompts"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("serve", help="start the API and the dashboard")
    p.add_argument("--mode", choices=["api", "dashboard", "full"], default="full")
    p.add_argument("--host", default=config.host(), help="default: %(default)s")
    p.add_argument("--api-port", type=int, default=config.api_port())
    p.add_argument("--dashboard-port", type=int, default=config.dashboard_port())
    p.add_argument(
        "--load",
        action="append",
        default=[],
        metavar="FILE_OR_MODULE",
        help="import this first, so its decorated functions can be tested (repeatable)",
    )
    p.set_defaults(run=serve)

    p = commands.add_parser("test", help="test decorated functions; exit code 1 on failure")
    p.add_argument("targets", nargs="+", metavar="FILE_OR_MODULE")
    p.add_argument("--function", help="only this function (name or full id)")
    p.add_argument("--improve", action="store_true", help="also search for a better prompt")
    p.add_argument("--max-iterations", type=int)
    p.add_argument("--concurrency", type=int, help="cases to run at the same time (default: 1)")
    p.add_argument(
        "--priority",
        choices=PRIORITIES,
        help="only cases that are at least this important; functions without any are skipped",
    )
    p.add_argument("--fail-under", type=float, metavar="SCORE", help="target score, 0 to 1")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--report",
        action="append",
        default=[],
        metavar="FILE",
        help="also write a report; its ending chooses html, md, csv, json or xml (repeatable)",
    )
    cli_usage.add_limits(p)
    p.set_defaults(run=test)

    p = commands.add_parser("report", help="write a report about recorded test runs")
    p.add_argument("--function", help="only this function (full id)")
    p.add_argument("--limit", type=int, default=20, help="newest runs to include (default: 20)")
    p.add_argument("--output", metavar="FILE", help="default: Markdown on the screen")
    p.set_defaults(run=report)

    p = commands.add_parser("insights", help="show what stands out in recorded test runs")
    p.add_argument("--function", help="only this function (full id)")
    p.set_defaults(run=show_insights)

    p = commands.add_parser("prompts", help="show the prompt history of a function")
    p.add_argument("function", help="full id")
    p.add_argument("--show", type=int, metavar="VERSION")
    p.add_argument("--diff", type=int, nargs=2, metavar=("OLD", "NEW"))
    p.set_defaults(run=prompts)

    p = commands.add_parser("optimize", help="turn a request into a better prompt")
    p.add_argument("request", nargs="?")
    p.add_argument("--file", help="a JSON, JSON Lines or YAML file with several requests")
    p.add_argument("--concurrency", type=int, default=3, help="requests at the same time")
    p.add_argument("--expected", default="", help="what a good result looks like")
    p.add_argument("--product", default="", help="name that must appear")
    p.add_argument("--exclude", action="append", default=[], metavar="WORD")
    p.add_argument("--require", action="append", default=[], metavar="REQUIREMENT")
    p.add_argument("--json", action="store_true")
    cli_usage.add_limits(p)
    p.set_defaults(run=optimize)

    cli_pool.add_commands(commands)
    cli_usage.add_commands(commands)

    users = commands.add_parser("user", help="manage who may use the server")
    actions = users.add_subparsers(dest="action", required=True)

    def add_action(name: str, run, help: str, names_user: bool = True):
        action = actions.add_parser(name, help=help)
        if names_user:
            action.add_argument("name")
        action.set_defaults(run=run)
        return action

    add_action("list", user_list, "show all users", names_user=False)
    add = add_action("add", user_add, "add a user; the first one turns the login on")
    add.add_argument("--role", choices=ROLES, default="member")
    change = add_action("password", user_password, "set a new password")
    for p in (add, change):
        p.add_argument("--password-stdin", action="store_true", help="read it from the input")
    add_action("role", user_role, "change what a user may do").add_argument("role", choices=ROLES)
    add_action("remove", user_remove, "remove a user and their tokens")
    p = add_action("token", user_token, "create an API token for scripts")
    p.add_argument("--name", dest="token_name", required=True, help="what the token is for")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    # Prompts can hold characters that a Windows console code page lacks.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    args = build_parser().parse_args(argv)
    try:
        # Commands that call the LLM have these options.
        with usage.limit(getattr(args, "max_tokens", None), getattr(args, "max_cost", None)):
            return args.run(args)
    except BudgetExceeded as error:
        print(f"Error: {error}", file=sys.stderr)
        return cli_usage.OVER_BUDGET
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
