"""Command line: ``autopromptix serve | test | optimize``."""

import argparse
import importlib
import importlib.util
import json
import logging
import signal
import sys
from pathlib import Path
from time import sleep as _wait
from typing import Optional

from . import config
from .core import get_provider, get_test_registry, test_runner
from .core.prompt_optimizer import PromptOptimizer, build_request
from .core.runtime import run_sync
from .version import __version__


def load_target(target: str):
    """Import a Python file or module so that its decorated functions register."""
    path = Path(target)
    if path.suffix != ".py":
        sys.path.insert(0, str(Path.cwd()))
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
    spec.loader.exec_module(module)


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
            shown = "127.0.0.1" if server.host == "0.0.0.0" else server.host
            print(f"{label}: http://{shown}:{server.port}")
        provider = get_provider()
        print(f"LLM provider: {provider.name}" + (" (no real LLM)" if provider.is_mock else ""))
        print(f"Functions loaded: {len(get_test_registry())}")
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print(
                "Warning: there is no login. Everyone who can reach this address can run the "
                "loaded functions and use your API key."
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
    """Exit code 0: every function reached the target as it is. 1: one did not."""
    _load_all(args.targets)
    function_ids = list(get_test_registry())
    if args.function:
        function_ids = [f for f in function_ids if args.function in (f, f.rpartition(".")[2])]
    if not function_ids:
        raise ValueError("No matching functions. Decorate them with @autopromptix.test(...)")

    reports = [
        test_runner.run(
            function_id,
            max_iterations=args.max_iterations,
            target_score=args.fail_under,
            auto_improve=args.improve,
        )
        for function_id in function_ids
    ]
    if args.json:
        print(json.dumps([r.to_dict() for r in reports], default=str, ensure_ascii=False, indent=2))
        return 0 if all(r.passed for r in reports) else 1

    for report in reports:
        print(
            f"{'PASS' if report.passed else 'FAIL'}  {report.function_id}  "
            f"score {report.initial_score:.2f} (target {report.target_score:.2f}, "
            f"{report.case_count} cases)"
        )
        for result in report.results:
            if result.prompt_version == "v0" and not result.passed:
                print(f"      {result.test_name}: {result.error or f'score {result.score:.2f}'}")
        if report.improved:
            print(f"      Best version found: {report.best_score:.2f}")
            if report.best_prompt != report.initial_prompt:
                print("      Prompt:\n        " + report.best_prompt.replace("\n", "\n        "))
            for name, value in report.best_parameters.items():
                print(f"      {name}: {value}")
        for note in report.notes:
            print(f"      Note: {note}")
    failed = sum(not report.passed for report in reports)
    print(f"\n{len(reports) - failed} passed, {failed} failed")
    return 1 if failed else 0


def optimize(args) -> int:
    request = build_request(
        args.request, args.expected, args.product, args.exclude, args.require
    )

    async def follow():
        async for update in PromptOptimizer().stream(request):
            if update["type"] == "final_results":
                return update["data"]
            if not args.json:
                print(update["data"]["message"], file=sys.stderr)

    result = run_sync(follow())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if result["is_mock"]:
        print("Warning: mock provider: the scores mean nothing. Set an API key.", file=sys.stderr)
    print(f"\n{result['message']}\n\n{result['best_prompt']}")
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
    p.add_argument("--fail-under", type=float, metavar="SCORE", help="target score, 0 to 1")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=test)

    p = commands.add_parser("optimize", help="turn a request into a better prompt")
    p.add_argument("request")
    p.add_argument("--expected", default="", help="what a good result looks like")
    p.add_argument("--product", default="", help="name that must appear")
    p.add_argument("--exclude", action="append", default=[], metavar="WORD")
    p.add_argument("--require", action="append", default=[], metavar="REQUIREMENT")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=optimize)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    # Prompts can hold characters that a Windows console code page lacks.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
