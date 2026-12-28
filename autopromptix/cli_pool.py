"""Command line: ``autopromptix pool ...`` for test data pools."""

import getpass
import json
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from .core import check_pool, pool_assistant, test_data_manager
from .core.pool_assistant import METHODS
from .core.pool_files import EXPORT_FORMATS, add_case, export_pool, import_file
from .core.pool_quality import MIN_CASES, SEVERITIES
from .core.pool_templates import TEMPLATES, describe_templates, fill_from_template
from .core.test_data_pool import CASE_GROUPS, PRIORITIES, TestDataPool
from .core.values import to_json, to_text

# Names on the command line -> names in the pool.
TYPES = dict(zip(("usual", "edge", "negative"), CASE_GROUPS))


def _author(args) -> Optional[str]:
    if args.author:
        return args.author
    try:
        return getpass.getuser()
    except (ImportError, KeyError, OSError):  # For example in a container.
        return None


def _edit(args, note: str, base_version: Optional[int] = None):
    return test_data_manager.edit(
        args.name, author=_author(args), note=args.note or note, base_version=base_version
    )


def _line(value: Any, length: int = 60) -> str:
    text = " ".join((to_text(value) or "").split())
    return text if len(text) <= length else text[: length - 3] + "..."


def _describe_case(case: dict[str, Any]) -> str:
    kind = next(name for name, group in TYPES.items() if group == case["type"])
    details = [kind, case["priority"], case.get("category"), *(f"#{tag}" for tag in case["tags"])]
    expected = "(none)" if case["expected_output"] is None else _line(case["expected_output"])
    return f"{_line(case['input'])} -> {expected}  [{', '.join(filter(None, details))}]"


def _show_cases(pool: TestDataPool):
    for case_id, case in pool.cases_by_id().items():
        print(f"{case_id}  {_describe_case(case)}")


def _saved(pool: TestDataPool, text: str) -> int:
    print(f"{text}. {pool.name} is at version {pool.version} with {pool.total_cases} cases.")
    return 0


# Pools ----------------------------------------------------------------------


def list_pools(args) -> int:
    for name in test_data_manager.list_pools():
        pool = test_data_manager.require_pool(name)
        edited = ", edited by hand since" if pool.modified else ""
        print(f"{name}  {pool.total_cases} cases, version {pool.version}{edited}")
    return 0


def list_templates(args) -> int:
    for template in describe_templates():
        print(f"{template['name']}  {template['total_cases']} cases. {template['description']}.")
        print(f"    {template['advice']}")
    return 0


def show(args) -> int:
    if args.version is None:
        pool = test_data_manager.require_pool(args.name)
    else:
        found = test_data_manager.get_version(args.name, args.version)
        if found is None:
            raise ValueError(f"The pool {args.name} has no version {args.version}")
        pool = found["pool"]
    if args.json:
        print(export_pool(pool, "json"), end="")
        return 0
    edited = ", edited by hand since" if pool.modified else ""
    print(f"{pool.name} ({pool.category}), version {pool.version}{edited}")
    if pool.description:
        print(pool.description)
    _show_cases(pool)
    return 0


def create(args) -> int:
    pool = TestDataPool(args.name, args.description or "", args.category or "general")
    if args.template:
        fill_from_template(pool, args.template)
    note = f"Created from the template {args.template}" if args.template else "Created"
    test_data_manager.create_pool(
        pool, replace=False, author=_author(args), note=args.note or note
    )
    if args.template:
        print(TEMPLATES[args.template]["advice"])
    return _saved(pool, "Created")


def edit(args) -> int:
    if args.description is None and args.category is None:
        raise ValueError("Give --description or --category")
    with _edit(args, "Details changed") as pool:
        if args.description is not None:
            pool.description = args.description
        if args.category is not None:
            pool.category = args.category
    return _saved(pool, "Changed")


def delete(args) -> int:
    if not test_data_manager.delete_pool(args.name, args.purge):
        raise ValueError(f"Test data pool not found: {args.name}")
    if args.purge:
        print(f"Deleted {args.name} and all its versions")
    else:
        latest = test_data_manager.get_versions(args.name, 1)[0]["version"]
        print(f"Deleted {args.name}. To undo: autopromptix pool restore \"{args.name}\" {latest}")
    return 0


# Cases ----------------------------------------------------------------------


def _case_fields(args) -> dict[str, Any]:
    """The fields of a case that were given as options."""

    fields = {
        "description": args.description,
        "weight": args.weight,
        "priority": args.priority,
        "category": args.category,
        "tags": args.tag,
        "type": args.type and TYPES[args.type],
    }
    found = {name: value for name, value in fields.items() if value is not None}
    for name, text, as_json in (
        ("input", args.input, args.input_json),
        ("expected_output", args.expected, args.expected_json),
    ):
        if text is not None:
            found[name] = text
        elif as_json is not None:
            try:
                found[name] = json.loads(as_json)
            except json.JSONDecodeError as error:
                raise ValueError(f"Not valid JSON: {as_json!r} ({error})") from error
    return found


def add(args) -> int:
    with _edit(args, "Case added") as pool:
        case = add_case(pool, {"id": args.id, **_case_fields(args)})
    return _saved(pool, f"Added {case.id}")


def edit_case(args) -> int:
    changes = _case_fields(args)
    if not changes:
        raise ValueError("Give at least one field to change")
    with _edit(args, f"Changed {args.case_id}") as pool:
        pool.update_test_case(args.case_id, changes)
    return _saved(pool, f"Changed {args.case_id}")


def remove_case(args) -> int:
    with _edit(args, f"Deleted {', '.join(args.case_id)}") as pool:
        for case_id in args.case_id:
            pool.remove_test_case(case_id)
    return _saved(pool, f"Deleted {', '.join(args.case_id)}")


# Files ----------------------------------------------------------------------


def import_cases(args) -> int:
    path = Path(args.file)
    pool, result = import_file(
        test_data_manager,
        args.name,
        path.read_bytes().decode("utf-8-sig"),
        path.suffix.lstrip(".").lower(),
        replace=args.replace,
        author=_author(args),
        note=args.note or f"Imported from {path.name}",
    )
    return _saved(pool, ", ".join(f"{count} {what}" for what, count in result.items()))


def export(args) -> int:
    ending = Path(args.output).suffix.lstrip(".").lower() if args.output else ""
    text = export_pool(
        test_data_manager.require_pool(args.name),
        args.format or {"yml": "yaml"}.get(ending, ending) or "json",
    )
    if args.output:
        Path(args.output).write_bytes(text.encode("utf-8"))
    else:
        print(text.removeprefix("\ufeff"), end="")
    return 0


# Quality and proposals ------------------------------------------------------


def check(args) -> int:
    """Exit code 0: nothing serious. 1: an issue at least as serious as --fail-on. 2: no pool."""
    from .cli import load_target  # It imports this module.

    for target in args.load:
        load_target(target)
    names = args.name or test_data_manager.list_pools()
    if not names:
        raise ValueError("There are no pools")
    found = {
        name: check_pool(test_data_manager.require_pool(name), args.min_cases) for name in names
    }
    no_llm = False
    for name in names if args.ask_llm else ():
        answer = pool_assistant.check_outputs(test_data_manager.require_pool(name))
        print(f"{name}: {answer['message']}", file=sys.stderr)
        if answer["is_mock"]:
            no_llm = True  # What the rules found is still worth reading.
            break
        found[name] += answer["issues"]
    if args.json:
        print(to_json(found, indent=2))
    else:
        for name, issues in found.items():
            for issue in issues:
                print(f"{issue['severity'].upper():7}  {name}: {issue['message']}")
            if not issues:
                print(f"OK       {name}")
    if no_llm:
        return 2
    serious = SEVERITIES[: SEVERITIES.index(args.fail_on) + 1] if args.fail_on != "never" else ()
    return int(any(i["severity"] in serious for issues in found.values() for i in issues))


def _review(items: list[Any], show_item: Callable[[Any], str]) -> list[Any]:
    """Ask about each proposal at the keyboard and return the accepted ones."""
    accepted: list[Any] = []
    for number, item in enumerate(items):
        print(show_item(item))
        while True:
            try:
                answer = input("Accept? [y]es, [n]o, [a]ll the rest, [q]uit: ").strip().lower()
            except EOFError:  # Nobody is there to accept anything.
                print()
                return accepted
            if answer in ("y", "n", "a", "q"):
                break
        if answer == "a":
            return accepted + items[number:]
        if answer == "q":
            return accepted
        if answer == "y":
            accepted.append(item)
    return accepted


def generate(args) -> int:
    from .cli import load_target  # It imports this module.

    for target in args.load:
        load_target(target)
    pool = test_data_manager.require_pool(args.name)
    proposal = pool_assistant.generate(pool, args.count, args.function, args.instructions)
    print(proposal["message"], file=sys.stderr)
    if proposal["is_mock"]:
        return 2
    return _offer(args, pool, proposal["cases"], "Generated cases")


def from_calls(args) -> int:
    from .cli import load_target  # It imports this module.

    for target in args.load:
        load_target(target)
    pool = test_data_manager.require_pool(args.name)
    proposal = pool_assistant.from_calls(pool, args.count, args.function, args.failed)
    print(proposal["message"], file=sys.stderr)
    return _offer(args, pool, proposal["cases"], "Cases from calls")


def _offer(args, pool: TestDataPool, cases: list[dict[str, Any]], what: str) -> int:
    """Write the proposed cases to a file, ask about each one, or only show them."""
    if args.output:
        lines = "".join(to_json(case) + "\n" for case in cases)
        Path(args.output).write_text(lines, encoding="utf-8")
        print(
            f"Correct {args.output} and delete what is wrong, then: "
            f'autopromptix pool import "{args.name}" {args.output}',
            file=sys.stderr,
        )
        return 0
    if not args.review:
        for case in cases:
            print(to_json(case))
        print("Nothing was stored. Use --review or --output FILE.", file=sys.stderr)
        return 0
    accepted = _review(cases, _describe_case)
    if not accepted:
        print("Nothing was accepted")
        return 0
    with _edit(args, f"{what} accepted: {len(accepted)}", pool.version) as pool:
        for case in accepted:
            add_case(pool, case)
    return _saved(pool, f"Added {len(accepted)} cases")


def classify(args) -> int:
    pool = test_data_manager.require_pool(args.name)
    proposal = pool_assistant.classify(pool, args.method, args.overwrite)
    print(f"By {proposal['method']}: {proposal['message']}", file=sys.stderr)
    if proposal["method"] == "none":
        return 2

    def describe(change: dict[str, Any]) -> str:
        tags = " ".join(f"#{tag}" for tag in change["tags"])
        return f"{change['id']}  {_line(change['input'])}  =>  {change['category']} {tags}"

    return _change(
        args, pool, proposal["changes"], describe, ("category", "tags"), "Cases classified"
    )


def _change(args, pool: TestDataPool, changes: list, describe: Callable, fields: tuple, what: str):
    """Show the proposed changes, or with --review ask about each and make the accepted ones."""
    if not args.review:
        for change in changes:
            print(describe(change))
        if changes:
            print("Nothing was stored. Use --review to accept.", file=sys.stderr)
        return 0
    accepted = _review(changes, describe)
    if not accepted:
        print("Nothing was accepted")
        return 0
    with _edit(args, f"{what}: {len(accepted)}", pool.version) as pool:
        for change in accepted:
            pool.update_test_case(change["id"], {name: change[name] for name in fields})
    return _saved(pool, f"Changed {len(accepted)} cases")


def prioritize(args) -> int:
    pool = test_data_manager.require_pool(args.name)
    proposal = pool_assistant.prioritize(pool, args.overwrite)
    print(proposal["message"], file=sys.stderr)

    def describe(change: dict[str, Any]) -> str:
        return (
            f"{change['id']}  {_line(change['input'])}  {change['before']} => "
            f"{change['priority']}: {change['why']}"
        )

    return _change(
        args, pool, proposal["changes"], describe, ("priority",), "Priorities changed"
    )


# Versions -------------------------------------------------------------------


def versions(args) -> int:
    found = test_data_manager.get_versions(args.name, args.limit)
    if not found:
        raise ValueError(f"Test data pool not found: {args.name}")
    pool = test_data_manager.load_pool(args.name)
    for version in found:
        current = "  <- now" if pool and pool.version == version["version"] else ""
        if current and pool.modified:
            current = "  <- now, but edited by hand since"
        about = "  ".join(filter(None, [version["author"], version["note"]]))
        when = (version["created"] or "unknown time")[:19].replace("T", " ")
        print(f"{version['version']}  {when}  {version['total_cases']} cases  {about}{current}")
    return 0


def diff(args) -> int:
    changes = test_data_manager.compare_versions(args.name, args.old, args.new)
    for name, detail in changes["details"].items():
        print(f"~ {name}: {_line(detail['before'])} => {_line(detail['after'])}")
    for sign, kind in (("-", "removed"), ("+", "added")):
        for case in changes[kind]:
            print(f"{sign} {case['id']}  {_describe_case(case)}")
    for change in changes["changed"]:
        for field in change["fields"]:
            before, after = (_line(change[side][field]) for side in ("before", "after"))
            print(f"~ {change['id']}  {field}: {before} => {after}")
    if not any(changes.values()):
        print("They are the same")
    return 0


def restore(args) -> int:
    pool = test_data_manager.restore_version(args.name, args.version, author=_author(args))
    return _saved(pool, f"Restored version {args.version}")


# Arguments ------------------------------------------------------------------


def add_commands(commands):
    pools = commands.add_parser("pool", help="manage test data pools")
    actions = pools.add_subparsers(dest="action", required=True)

    def action(name: str, run: Callable, help: str, named: bool = True, changes: bool = False):
        p = actions.add_parser(name, help=help)
        if named:
            p.add_argument("name", help="name of the pool")
        if changes:
            p.add_argument("--note", help="why, for the list of versions")
            p.add_argument("--author", help="default: your user name on this computer")
        p.set_defaults(run=run)
        return p

    action("list", list_pools, "show all pools", named=False)
    action("templates", list_templates, "show the templates for new pools", named=False)

    p = action("show", show, "show the cases of a pool")
    p.add_argument("--version", type=int)
    p.add_argument("--json", action="store_true")

    for name, run, text in (
        ("create", create, "create a pool"), ("edit", edit, "change description or category"),
    ):  # fmt: skip
        p = action(name, run, text, changes=True)
        p.add_argument("--description")
        p.add_argument("--category")
        if name == "create":
            p.add_argument("--template", choices=TEMPLATES, help="fill it with ready-made cases")

    p = action("delete", delete, "delete a pool; its versions stay and can be restored")
    p.add_argument("--purge", action="store_true", help="delete all versions too, for good")

    for name, run, text in (
        ("add", add, "add a case"), ("edit-case", edit_case, "change fields of a case"),
    ):  # fmt: skip
        p = action(name, run, text, changes=True)
        if name == "add":
            p.add_argument("--id", help="default: made from the name of the pool")
        else:
            p.add_argument("case_id")
        given = p.add_mutually_exclusive_group(required=name == "add")
        given.add_argument("--input", metavar="TEXT")
        given.add_argument("--input-json", metavar="JSON", help="for example a number or an object")
        given = p.add_mutually_exclusive_group()
        given.add_argument("--expected", metavar="TEXT", help="the expected output")
        given.add_argument("--expected-json", metavar="JSON", help="null: nothing is expected")
        p.add_argument("--description")
        p.add_argument("--type", choices=TYPES)
        p.add_argument("--priority", choices=PRIORITIES, help="which cases run first, or at all")
        p.add_argument("--weight", type=float, help="how much the case counts in the score")
        p.add_argument("--category")
        p.add_argument("--tag", action="append", help="repeatable; replaces the present tags")

    p = action("remove-case", remove_case, "delete cases", changes=True)
    p.add_argument("case_id", nargs="+")

    p = action("import", import_cases, "add the cases of a file, or a new pool", changes=True)
    p.add_argument("file", help=".csv, .json, .jsonl or .yaml")
    p.add_argument("--replace", action="store_true", help="delete the cases that are not in it")

    p = action("export", export, "write a pool to a file or the screen")
    p.add_argument("--format", choices=EXPORT_FORMATS, help="default: by the ending, or json")
    p.add_argument("--output", metavar="FILE")

    p = action("check", check, "look for weak spots; exit code 1 if there are any", named=False)
    p.add_argument("name", nargs="*", help="default: all pools")
    p.add_argument(
        "--fail-on", choices=(*SEVERITIES, "never"), default="error", help="default: %(default)s"
    )
    p.add_argument("--min-cases", type=int, default=MIN_CASES, help="default: %(default)s")
    p.add_argument("--json", action="store_true")
    p.add_argument("--ask-llm", action="store_true",
                   help="also look for wrong expected outputs, which costs tokens")  # fmt: skip
    p.add_argument("--load", action="append", default=[], metavar="FILE_OR_MODULE",
                   help="import the function that is tested, for its prompt")  # fmt: skip

    for name, run, text, why in (
        ("generate", generate, "let the LLM propose new cases", "for its prompt"),
        ("from-calls", from_calls, "propose cases from recorded calls, without an LLM",
         "for the names of its arguments"),
    ):  # fmt: skip
        p = action(name, run, text, changes=True)
        p.add_argument("--count", type=int, default=10, help="default: %(default)s")
        p.add_argument("--load", action="append", default=[], metavar="FILE_OR_MODULE",
                       help=f"import the function that is tested, {why}")  # fmt: skip
        p.add_argument("--function", metavar="ID", help="default: the one that uses the pool")
        if name == "generate":
            p.add_argument("--instructions", default="", help="what the cases should be about")
        else:
            p.add_argument("--failed", action="store_true", help="only calls that raised an error")
        p.add_argument("--review", action="store_true", help="ask about each case, then add it")
        p.add_argument("--output", metavar="FILE", help="write them as JSON Lines, to be edited")

    p = action("classify", classify, "propose categories and tags", changes=True)
    p.add_argument("--method", choices=METHODS, default="auto",
                   help="auto: the LLM if there is one, otherwise rules")  # fmt: skip
    p.add_argument("--overwrite", action="store_true", help="also cases that have a category")
    p.add_argument("--review", action="store_true", help="ask about each case, then change it")

    p = action("prioritize", prioritize, "propose priorities, from recorded runs", changes=True)
    p.add_argument("--overwrite", action="store_true",
                   help="also cases with another priority than normal")  # fmt: skip
    p.add_argument("--review", action="store_true", help="ask about each case, then change it")

    p = action("versions", versions, "show the versions of a pool, the newest first")
    p.add_argument("--limit", type=int, default=50)

    p = action("diff", diff, "show what changed between two versions")
    p.add_argument("old", type=int)
    p.add_argument("new", type=int, nargs="?", help="default: the pool as it is now")

    p = action("restore", restore, "make an old version the present one")
    p.add_argument("version", type=int)
    p.add_argument("--author", help="default: your user name on this computer")
