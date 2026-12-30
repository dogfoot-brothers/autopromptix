"""The ``autopromptix`` command. docs/CLI.md describes it."""

import argparse
import getpass
import importlib
import importlib.util
import logging
import signal
import sys
import traceback
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from time import sleep as _wait
from typing import Optional

from . import cli_pool, cli_usage, config
from .core import (
    accounts,
    call_watcher,
    failure_analysis,
    get_provider,
    get_test_registry,
    insights,
    monitor,
    period_report,
    prompt_comparison,
    refactoring,
    storage,
    test_runner,
    usage,
    webhooks,
)
from .core.accounts import ROLES
from .core.agent_tasks import load_tasks, register_tasks
from .core.budgets import CALLS, BudgetExceeded, format_amount
from .core.comparison import GROUPINGS
from .core.diagnosis import diagnose_run, explain_failures
from .core.period_report import render_period
from .core.prompt_files import PromptFile, fitting_scorer
from .core.prompt_optimizer import PromptOptimizer, build_request, optimize_many
from .core.quality import assess
from .core.reports import (
    describe_held_out,
    describe_usage,
    pool_label,
    prompt_diff,
    render_reports,
    write_report,
)
from .core.runtime import run_sync
from .core.test_data_pool import PRIORITIES, load_cases
from .core.test_runner import BASELINE, NoMatchingCasesError, better_prompt
from .core.tokens import format_money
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


def _matching_functions(name: Optional[str]) -> list[str]:
    """The loaded functions, or those with this full id or its end, like ``Class.method``."""
    return [f for f in get_test_registry() if not name or f".{f}".endswith(f".{name}")]


def _one_function(name: Optional[str]) -> str:
    found = _matching_functions(name)
    if len(found) != 1:
        choice = f" Choose one with --function: {', '.join(found)}" if found else ""
        raise ValueError(f"{len(found)} functions match, but exactly one is needed.{choice}")
    return found[0]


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
    function_ids = _matching_functions(args.function)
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
                repeat=args.repeat,
                priority=args.priority,
                holdout=args.holdout,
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
    return _show_tests(args, reports, errors)


def _register_cases(args, file: PromptFile) -> str:
    cases = load_cases(args.cases)
    scorer = args.scorer or fitting_scorer(cases)
    if scorer == "llm" and not args.scorer:
        print(
            "The expected outputs are free text, so an LLM grades the answers. That is one more "
            "request for each answer. --scorer chooses another way.",
            file=sys.stderr,
        )
    return file.register(cases, args.provider, args.writer, scorer)


def _register_tasks(args, file: PromptFile) -> str:
    if args.scorer:
        raise ValueError("Tasks have checks of their own, so --scorer does not go with --tasks")
    tasks = load_tasks(args.tasks)
    function_id = register_tasks(file, tasks, args.provider, args.writer)
    print(
        f"Claude Code does {len(tasks)} tasks for each measurement, each in a session of its own.",
        file=sys.stderr,
    )
    return function_id


def improve(args) -> int:
    """Exit code 0: the prompt, or the better one that was found, reaches the target."""
    file = PromptFile.read(args.file)
    if get_provider(args.provider).is_mock:
        raise ValueError(
            "This needs an LLM. Set an API key, or use the login of Claude Code or Codex with "
            "--provider claude-code or --provider codex"
        )
    function_id = _register_tasks(args, file) if args.tasks else _register_cases(args, file)
    report = test_runner.run(
        function_id,
        max_iterations=args.max_iterations,
        target_score=args.target,
        auto_improve=not args.check,
        concurrency=args.concurrency,
        repeat=args.repeat,
        holdout=args.holdout,
    )
    exit_code = _show_tests(args, [report], {}, as_diff=True)
    better = better_prompt(report.to_dict())
    if not better:
        return exit_code
    if args.write:
        file.write(better)
        print(f"Wrote the better prompt to {args.file}", file=sys.stderr)
    else:
        print(f"{args.file} was not changed. --write does that.", file=sys.stderr)
    return 0 if exit_code == 1 and report.best_score >= report.target_score else exit_code


def serve_mcp(args) -> int:
    from .mcp_server import create_server

    server = create_server()
    with redirect_stdout(sys.stderr):  # The output belongs to the protocol.
        _load_all(args.targets)
    server.run()
    return 0


def _show_tests(args, reports: list, errors: dict[str, str], as_diff: bool = False) -> int:
    """Print and write what the runs found. Returns the exit code of ``autopromptix test``."""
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
        stored = report.to_dict()
        advice = {d["test_name"]: d for d in diagnose_run(stored)}
        for result in report.results:
            if result.prompt_version == BASELINE and not result.passed:
                print(f"      {result.test_name}: {result.error or f'score {result.score:.2f}'}")
                if result.test_name in advice:
                    print(f"        {_advice(advice[result.test_name])}")
        _print_quality(assess(stored))
        if report.improved:
            print(f"      Best version found: {report.best_score:.2f}")
            if describe_held_out(report.to_dict()):
                print(f"      {describe_held_out(report.to_dict())}")
            prompt = better_prompt(report.to_dict())
            if prompt:
                title = "Changes" if as_diff else "Prompt"
                text = prompt_diff(report.initial_prompt, prompt) if as_diff else prompt
                print(f"      {title}:\n        " + text.replace("\n", "\n        "))
            for name, value in report.best_parameters.items():
                print(f"      {name}: {value}")
        used = describe_usage(report.to_dict())
        if used:
            print(f"      Usage: {used}")
        for note in report.notes:
            print(f"      Note: {note}")
    for function_id, error in errors.items():
        print(f"ERROR {function_id}  {error}")
    if not as_diff:
        summary = f"\n{len(reports) - failed} passed, {failed} failed"
        print(summary + (f", {len(errors)} could not run" if errors else ""))
    return exit_code


def _advice(diagnosis: dict) -> str:
    return f"{diagnosis['label']}. {diagnosis['suggestion']}"


def _print_quality(quality: dict):
    level = "not at all" if quality["level"] == "none" else quality["level"]
    print(f"      How far to trust the score: {level} ({quality['trust']:.2f})")
    for reason in quality["reasons"]:
        if reason["severity"] == "warning":
            print(f"        {reason['message']}")


def failures(args) -> int:
    """Why the cases of one run failed, or what the failures of several runs have in common."""
    if args.run_id:
        run = storage.get_run(args.run_id)
        if run is None:
            raise ValueError("Test run not found")
        found, note = explain_failures(run) if args.llm else (diagnose_run(run), None)
        for diagnosis in found:
            print(f"{diagnosis['test_name']}: {diagnosis['label']}. {diagnosis['explanation']}")
            print(f"    {diagnosis['suggestion']}")
        print(note or ("" if found else "Every case passed."))
        return 0
    if args.llm:
        raise ValueError("--llm explains one run. Name it with --run")
    found = failure_analysis.patterns(args.function, args.runs)
    print(f"{found['failed_cases']} of {found['cases']} cases fail ({found['runs']} runs)")
    for diagnosis in found["diagnoses"]:
        names = ", ".join(diagnosis["examples"])
        print(f"  {diagnosis['cases']}  {diagnosis['label']}: {names}")
    for text in found["concentrations"]:
        print(f"WARNING  {text}")
    if found["failed_cases"] and not found["concentrations"]:
        print("The failures do not clearly concentrate anywhere.")
    return 0


def compare(args) -> int:
    _load_all(args.targets)
    result = prompt_comparison.compare(
        _one_function(args.function),
        args.prompts,
        args.model,
        args.by,
        concurrency=args.concurrency,
        repeat=args.repeat,
    )
    if args.json:
        print(to_json(result, indent=2))
        return 0
    for number, variant in enumerate(result["variants"], 1):
        print(
            f"[{number}] {variant['label']}: score {variant['score']:.2f}, "
            f"{variant['passed_cases']} of {result['case_count']} passed, "
            f"{variant['average_seconds']:.1f} s per call"
            + ("" if variant["cost"] is None else f", {format_money(variant['cost'])}")
        )
    print()
    for scenario in result["scenarios"]:
        scores = "  ".join(
            f"[{n}] {'-' if s['score'] is None else format(s['score'], '.2f')}"
            for n, s in enumerate(scenario["scores"], 1)
        )
        if scenario["best"] is None:
            verdict = "no difference"
        else:
            verdict = f"[{scenario['best'] + 1}] leads"
            verdict += "" if scenario["clear"] else ", but that can be chance"
        print(f"{scenario['name']} ({scenario['cases']}): {scores}  {verdict}")
    for note in result["notes"]:
        print(f"Note: {note}")
    return 0


def refactor(args) -> int:
    _load_all(args.targets)
    function_id = _one_function(args.function)
    if not args.test:
        advice = refactoring.suggest(function_id, args.prompt)
        if advice["prompt"] is None:
            raise ValueError("No prompt was found in the function")
        for suggestion in advice["suggestions"]:
            print(suggestion["message"])
            for detail in suggestion["details"]:
                print(f"    {detail}")
        print("Measure them with --test" if advice["suggestions"] else "Nothing to tidy up.")
        return 0
    result = refactoring.test(
        function_id, args.prompt, concurrency=args.concurrency, repeat=args.repeat
    )
    for step in result["steps"]:
        print(
            f"{'ADOPTED ' if step['adopted'] else 'REJECTED'}  {step['message']} "
            f"Score {step['score']:.2f}, before {step['score_before']:.2f}"
        )
    if result["changed"]:
        print(
            f"\n{result['words_before']} words became {result['words_after']}. "
            f"Saved as version {result['saved_version']}:\n\n{result['prompt']}"
        )
    else:
        print("The prompt stays as it is.")
    for note in result["notes"]:
        print(f"Note: {note}")
    return 0


def _seconds(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:.2f} s"


def show_monitoring(args) -> int:
    """Exit code 1 for open alerts and used up budgets of ordinary calls, for use in scripts."""
    found = monitor.overview(args.minutes, args.function)
    for f in found["functions"]:
        print(
            f"{f['function_id']}: {f['calls']} calls, {f['failures']} failed, median "
            f"{_seconds(f['median_seconds'])}"
            + (f", {f['calls_missing']} more calls needed to judge" if f["calls_missing"] else "")
        )
    if not found["functions"]:
        print(f"No calls in the last {args.minutes} minutes.")
    for alert in found["alerts"]:
        print(f"ALERT  since {alert['timestamp']} UTC: {alert['message']}")
    budgets = usage.budgets.status_of_calls(args.function)
    for budget in budgets:
        used = format_amount(budget["spent"], budget["unit"])
        state = "" if budget["state"] == "ok" else f"  {budget['state'].upper()}"
        more = " or more, some usage is unknown" if budget["unknown"] else ""
        print(f"BUDGET  {budget['description']}, used: {used}{more}{state}")
    if not args.watch:
        return int(bool(found["alerts"]) or any(b["state"] == "exceeded" for b in budgets))

    def show(calls, missed):
        for call in calls:
            if args.function in (None, call["function_id"]):
                state = call["error"] or "ok"
                note = "" if call["unusual"] in (None, "failed") else f"  {call['unusual']}"
                print(
                    f"{call['timestamp']}  {call['function_id']}  {_seconds(call['seconds'])}  "
                    f"{state}{note}",
                    flush=True,
                )

    def show_alert(event, text, data):
        about_calls = event.startswith("alert.") or data.get("covers") == CALLS
        # A budget for all functions has no function_id.
        concerned = not args.function or data["function_id"] in (None, args.function)
        if about_calls and concerned:
            print(f"ALERT  {text}", flush=True)

    call_watcher.add_listener(show)
    webhooks.add_listener(show_alert)
    try:
        print("Press Ctrl+C to stop", flush=True)
        while True:
            call_watcher.poll()
            _wait(config.monitor_seconds() or 2)
    except KeyboardInterrupt:
        return 0
    finally:
        call_watcher.remove_listener(show)
        webhooks.remove_listener(show_alert)


def report(args) -> int:
    if args.days is not None:
        ending = Path(args.output).suffix.lstrip(".").lower() if args.output else "md"
        text = render_period(period_report.collect(args.days, args.function), ending)
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            print(text, end="")
        return 0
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
    p.add_argument("--mode", choices=["api", "dashboard", "full"], default="full",
                   help="what to start (default: full, which is both)")  # fmt: skip
    p.add_argument("--host", default=config.host(), help="default: %(default)s")
    p.add_argument("--api-port", type=int, default=config.api_port(), help="default: %(default)s")
    p.add_argument(
        "--dashboard-port", type=int, default=config.dashboard_port(), help="default: %(default)s"
    )
    p.add_argument(
        "--load",
        action="append",
        default=[],
        metavar="FILE_OR_MODULE",
        help="import this first, so its decorated functions can be tested (repeatable)",
    )
    p.set_defaults(run=serve)

    def add_run_options(p):
        p.add_argument(
            "--max-iterations", type=int, help="most prompt versions to try (default: 10)"
        )
        p.add_argument("--concurrency", type=int, help="cases to run at the same time (default: 1)")
        p.add_argument("--repeat", type=int, help="how often to run each case (default: 1)")
        p.add_argument(
            "--holdout",
            type=float,
            metavar="SHARE",
            help="share of the cases, 0 to 0.5, that the LLM does not see when it writes a prompt "
            "(default: 0.5 from 8 cases on)",
        )
        p.add_argument("--json", action="store_true", help="print full reports as JSON")
        p.add_argument(
            "--report",
            action="append",
            default=[],
            metavar="FILE",
            help="also write a report; its ending chooses html, md, csv, json or xml (repeatable)",
        )
        cli_usage.add_limits(p)

    p = commands.add_parser("test", help="test decorated functions; exit code 1 on failure")
    p.add_argument("targets", nargs="+", metavar="FILE_OR_MODULE")
    p.add_argument("--function", help="only this function (name or full id)")
    p.add_argument("--improve", action="store_true", help="also search for a better prompt")
    p.add_argument(
        "--priority",
        choices=PRIORITIES,
        help="only cases that are at least this important; functions without any are skipped",
    )
    p.add_argument("--fail-under", type=float, metavar="SCORE", help="target score, 0 to 1")
    add_run_options(p)
    p.set_defaults(run=test)

    p = commands.add_parser(
        "improve", help="improve the prompt in a text file, such as CLAUDE.md or a skill"
    )
    p.add_argument("file", help="the file with the prompt")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--cases", metavar="FILE",
        help="inputs and expected outputs as .csv, .json, .jsonl or .yaml",
    )  # fmt: skip
    source.add_argument(
        "--tasks", metavar="FILE",
        help="jobs that Claude Code does in practice folders, with checks, as .yaml or .json",
    )  # fmt: skip
    p.add_argument(
        "--provider", metavar="NAME[:MODEL]",
        help="who answers the cases: claude-code, codex, openai, anthropic, gemini or a plugin's",
    )  # fmt: skip
    p.add_argument(
        "--writer", metavar="NAME[:MODEL]",
        help="who writes better prompts and grades (default: the provider)",
    )  # fmt: skip
    p.add_argument(
        "--scorer",
        help="similarity, exact, contains, json, llm or the name of a plugin's "
        "(default: what fits the expected outputs)",
    )
    p.add_argument("--target", type=float, metavar="SCORE", help="0 to 1 (default: 0.85)")
    p.add_argument("--check", action="store_true", help="only measure the prompt")
    p.add_argument("--write", action="store_true", help="put a better prompt into the file")
    add_run_options(p)
    p.set_defaults(run=improve)

    p = commands.add_parser(
        "mcp", help="serve Claude Code, Codex and other MCP clients over standard input and output"
    )
    p.add_argument(
        "targets", nargs="*", metavar="FILE_OR_MODULE", help="with decorated functions to offer"
    )
    p.set_defaults(run=serve_mcp)

    p = commands.add_parser("report", help="write a report about recorded test runs")
    p.add_argument("--function", help="only this function (full id)")
    p.add_argument("--limit", type=int, default=20, help="newest runs to include (default: 20)")
    p.add_argument("--days", type=int, metavar="N",
                   help="sum up the last N days instead: scores, failures, cost")  # fmt: skip
    p.add_argument("--output", metavar="FILE", help="default: Markdown on the screen")
    p.set_defaults(run=report)

    p = commands.add_parser("insights", help="show what stands out in recorded test runs")
    p.add_argument("--function", help="only this function (full id)")
    p.set_defaults(run=show_insights)

    p = commands.add_parser("prompts", help="show the prompt history of a function")
    p.add_argument("function", help="full id")
    p.add_argument("--show", type=int, metavar="VERSION", help="print this prompt")
    p.add_argument(
        "--diff", type=int, nargs=2, metavar=("OLD", "NEW"), help="print what changed between two"
    )
    p.set_defaults(run=prompts)

    def add_measuring(name: str, run, help: str):
        p = commands.add_parser(name, help=help)
        p.add_argument("targets", nargs="+", metavar="FILE_OR_MODULE")
        p.add_argument("--function", help="name or full id; needed if there are several")
        p.add_argument("--concurrency", type=int, help="cases to run at the same time")
        p.add_argument("--repeat", type=int, help="how often to run each case")
        cli_usage.add_limits(p)
        p.set_defaults(run=run)
        return p

    p = add_measuring("compare", compare, "compare saved prompts and models on groups of cases")
    p.add_argument("--prompts", type=int, nargs="+", default=[], metavar="VERSION")
    p.add_argument(
        "--model",
        action="append",
        default=[],
        help="openai, or openai:gpt-4o for a certain model (repeatable)",
    )
    p.add_argument("--by", choices=GROUPINGS, default="tag", help="default: %(default)s")
    p.add_argument("--json", action="store_true")

    p = add_measuring("refactor", refactor, "suggest how to tidy up a prompt")
    p.add_argument("--prompt", type=int, metavar="VERSION", help="default: the one in the code")
    p.add_argument(
        "--test", action="store_true", help="measure the suggestions and save what does no harm"
    )

    p = commands.add_parser("failures", help="show why cases fail and what they have in common")
    p.add_argument("--function", help="only this function (full id)")
    p.add_argument("--runs", type=int, default=10, help="newest runs to look at (default: 10)")
    p.add_argument("--run", dest="run_id", metavar="RUN_ID", help="explain each case of this run")
    p.add_argument("--llm", action="store_true", help="with --run: ask the LLM as well")
    p.set_defaults(run=failures)

    p = commands.add_parser(
        "monitor", help="show the calls of decorated functions; exit code 1 with open alerts"
    )
    p.add_argument("--function", help="only this function (full id)")
    p.add_argument("--minutes", type=int, default=60, help="how far back (default: 60)")
    p.add_argument(
        "--watch", action="store_true",
        help="keep showing new calls and send alerts, without a server",
    )  # fmt: skip
    p.set_defaults(run=show_monitoring)

    p = commands.add_parser("optimize", help="turn a request into a better prompt")
    p.add_argument("request", nargs="?", help="what you would ask the model")
    p.add_argument("--file", help="a JSON, JSON Lines or YAML file with several requests")
    p.add_argument("--concurrency", type=int, default=3, help="requests at the same time")
    p.add_argument("--expected", default="", help="what a good result looks like")
    p.add_argument("--product", default="", help="name that must appear")
    p.add_argument(
        "--exclude", action="append", default=[], metavar="WORD",
        help="word that must not appear (repeatable)",
    )  # fmt: skip
    p.add_argument(
        "--require", action="append", default=[], metavar="REQUIREMENT",
        help="further requirement (repeatable)",
    )  # fmt: skip
    p.add_argument("--json", action="store_true", help="print the full result as JSON")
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
