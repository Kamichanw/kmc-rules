"""Scan a repository's production code for kmc-rules signals: print a scoreboard, or where each signal is.

Usage:
    cd my-research-repo
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --base HEAD~5     # scoreboard against 5 commits ago
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --locations       # where each signal is
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --changed main    # signals on lines changed since main
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 has no tomllib
    tomllib = None

# Signal key → (scoreboard label, the kmc-rules rule it points to).
_SIGNALS = {
    "copies": ("Copied functions and blocks", "Reuse before adding"),
    "fallbacks": ("Fallback reads", "Read required values directly"),
    "repeated_settings": ("Settings repeated across configs", "Experiment settings live in configs/"),
    "constant_fields": ("Single-value config fields", "Experiment settings live in configs/"),
    "asserts": ("assert statements", "Triage each check instead of converting it"),
    "guards": ("Assert-like guards", "Triage each check instead of converting it"),
    "broad_excepts": ("Broad except", "Let failures surface"),
    "prints": ("print in library code", "Log what informs a decision"),
    "side_effects": ("Library side effects", "Keep process-wide state at the entry point"),
    "path_imports": ("Code loaded by path", "Keep frozen code apart from live code"),
    "local_imports": ("Local imports without a reason", "Import at module scope"),
    "undocumented": ("Public API without docstring", "Document the contract, not the implementation"),
    "no_args": ("Docstrings without Args", "Document the contract, not the implementation"),
    "no_usage": ("Entry points without Usage", "Start each entry point with its usage"),
    "unannotated": ("Public functions not fully typed", "Mark visibility by production use"),
    "long_lines": ("Long lines", "Style"),
}
_SKIPPED_DIRS = {
    "tests",
    "test",
    "examples",
    "example",
    "third_party",
    "vendor",
    "venv",
    "site-packages",
    "build",
    "dist",
    "node_modules",
}
_CONFIG_SUFFIXES = (".yaml", ".yml")
_CONFIG_DIRS = {"configs", "config", "conf"}
_SHELL_SUFFIX = ".sh"
_USAGE = re.compile(r"^\s*Usage:\s*\S", re.MULTILINE)  # a `Usage:` line followed by a command
_ENV_FALLBACK = re.compile(r"\$\{oc\.env:[^,}]+,")
_SETTING = re.compile(r"^\s*([A-Za-z_][\w.-]*):\s+([^#\s][^#]*?)\s*(?:#.*)?$")
_TRIVIAL_SETTINGS = {"null", "true", "false", "[]", "{}", "|", "|+", "|-", ">", ">+", ">-"}
_MIN_SETTING_CHARS = 4  # shorter values, such as `8` or `1e-3`, repeat by coincidence
_CONFIG_NAME = re.compile(r"cfg|config", re.IGNORECASE)
_HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
_SIDE_EFFECT_CALLS = {
    "os.environ.setdefault",
    "os.environ.update",
    "os.environ.pop",
    "sys.path.insert",
    "sys.path.append",
    "sys.path.extend",
    "signal.signal",
}
_SIDE_EFFECT_ATTRIBUTES = {
    "putenv",
    "unsetenv",
    "set_start_method",
    "set_num_threads",
    "set_default_dtype",
    "use_deterministic_algorithms",
}
_PATH_LOADERS = {"spec_from_file_location", "SourceFileLoader", "run_path", "run_module"}
_CLI_DECORATORS = {"command", "group", "option", "argument", "pass_context", "pass_obj"}
_BAR_WIDTH = 20
_MIN_COPY_NODES = 20  # smaller functions, such as a Click group stub, aren't worth merging
_SIMILAR = 0.75
_BLOCK_STATEMENTS = 3
_MIN_BLOCK_NODES = 40  # smaller blocks, such as opening and reading one file, repeat by convention


@dataclass(frozen=True)
class _Hit:
    signal: str
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class _Function:
    path: str
    line: int
    name: str
    text: str
    top_level: bool
    dump: str
    kinds: tuple[str, ...]
    windows: tuple[tuple[int, str, str], ...]  # (line, text, shape) of each block of statements


def main() -> None:
    """Scan the working tree, then print the scoreboard or the signal locations the options ask for."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", help="Git ref to compare the scoreboard against, such as HEAD or a commit.")
    parser.add_argument("--locations", action="store_true", help="List where each signal is instead of counting.")
    parser.add_argument(
        "--changed",
        nargs="?",
        const="HEAD",
        metavar="REF",
        help="List only signals on lines changed since REF (default HEAD), untracked files included.",
    )
    args = parser.parse_args()

    repo = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    line_length, excludes = _ruff_settings(repo)
    paths = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    now_sources = {
        path: (repo / path).read_text(encoding="utf-8", errors="replace")
        for path in paths
        if _is_scanned(path, excludes) and (repo / path).is_file()
    }
    now, hits = _scan(now_sources, line_length)
    if args.changed:
        changed = _changed_lines(repo, args.changed)
        hits = [
            hit for hit in hits if hit.path in changed and (changed[hit.path] is None or hit.line in changed[hit.path])
        ]
        print(_render_locations(hits, scope=f"lines changed since {args.changed}", line_length=line_length))
    elif args.locations:
        print(_render_locations(hits, scope="production code", line_length=line_length))
    else:
        base = None
        if args.base:
            base_paths = _git(repo, "ls-tree", "-r", "-z", "--name-only", args.base).split("\0")
            base_sources = _read_at_ref(repo, args.base, [path for path in base_paths if _is_scanned(path, excludes)])
            base, _ = _scan(base_sources, line_length)
        print(_render_board(base, now, base_ref=args.base, line_length=line_length))


# ------------------------------------------------------------------
# Collecting files
# ------------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def _ruff_settings(repo: Path) -> tuple[int, list[str]]:
    settings = {}
    if tomllib is not None:
        for name, section in (("ruff.toml", ()), (".ruff.toml", ()), ("pyproject.toml", ("tool", "ruff"))):
            path = repo / name
            if not path.is_file():
                continue
            settings = tomllib.loads(path.read_text(encoding="utf-8"))
            for key in section:
                settings = settings.get(key, {})
            if settings:
                break
    excludes = [*settings.get("exclude", []), *settings.get("extend-exclude", [])]
    return settings.get("line-length", 120), [pattern.removeprefix("./").rstrip("/") for pattern in excludes]


def _is_scanned(path: str, excludes: list[str]) -> bool:
    """Keep production Python, shell entry points, and checked-in YAML; leave out tests, examples, and vendored code."""
    parts = PurePosixPath(path).parts
    if not parts or any(part.startswith(".") or part in _SKIPPED_DIRS for part in parts[:-1]):
        return False
    if any(fnmatch(path, pattern) or fnmatch(path, f"{pattern}/*") or pattern in parts for pattern in excludes):
        return False
    name = parts[-1]
    if name.endswith(_CONFIG_SUFFIXES) or (name.endswith(_SHELL_SUFFIX) and _is_entry_point(path)):
        return True
    return name.endswith(".py") and not (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def _read_at_ref(repo: Path, ref: str, paths: list[str]) -> dict[str, str]:
    batch = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{ref}:{path}\n" for path in paths).encode(),
        check=True,
        stdout=subprocess.PIPE,
    ).stdout
    sources = {}
    position = 0
    for path in paths:
        header_end = batch.index(b"\n", position)
        _, _, size = batch[position:header_end].split()
        start = header_end + 1
        sources[path] = batch[start : start + int(size)].decode("utf-8", errors="replace")
        position = start + int(size) + 1
    return sources


def _changed_lines(repo: Path, ref: str) -> dict[str, set[int] | None]:
    """Map each file changed since `ref` to its added or modified line numbers, or to None for a new untracked file."""
    changed: dict[str, set[int] | None] = {}
    path = None
    diff = _git(
        repo, "-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--src-prefix=a/", "--dst-prefix=b/", ref
    )
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = None if line == "+++ /dev/null" else line[6:]
            if path is not None:
                changed.setdefault(path, set())
        elif path is not None and (hunk := _HUNK.match(line)):
            start, count = int(hunk[1]), int(hunk[2] or 1)
            changed[path].update(range(start, start + count))
    for untracked in _git(repo, "ls-files", "-z", "--others", "--exclude-standard").split("\0"):
        if untracked:
            changed[untracked] = None
    return changed


# ------------------------------------------------------------------
# Finding signals
# ------------------------------------------------------------------


def _scan(sources: dict[str, str], line_length: int) -> tuple[Counter[str], list[_Hit]]:
    """Find every signal in the given files.

    Args:
        sources: File contents keyed by repository-relative path.
        line_length: Longest line that doesn't count as long.

    Returns:
        The counts per signal, plus `files` (Python files scanned), `lines` (code lines), `largest` (code lines in
        the largest module), `raises` (raise statements), and `unparsed` (Python files that failed to parse); and the
        hits. For copied code and repeated settings, the count is the number of extra copies and the hits are every
        copy.
    """
    counts = Counter()
    hits = []
    settings = defaultdict(list)
    trees = {}
    for path, source in sources.items():
        lines = source.splitlines()
        if path.endswith(_CONFIG_SUFFIXES):
            hits += [
                _Hit("fallbacks", path, number, text.strip())
                for number, text in enumerate(lines, 1)
                if _ENV_FALLBACK.search(text)
            ]
            if _CONFIG_DIRS.intersection(PurePosixPath(path).parts[:-1]):
                for number, text in enumerate(lines, 1):
                    setting = _SETTING.match(text)
                    if setting and _is_distinctive(*setting.groups()):
                        settings[f"{setting[1]}: {setting[2]}"].append((path, number))
            continue
        if path.endswith(_SHELL_SUFFIX):
            if not _USAGE.search(_shell_header(lines)):
                hits.append(_Hit("no_usage", path, 1, lines[0].strip() if lines else ""))
            continue
        code_lines = sum(1 for line in lines if line.strip() and not line.lstrip().startswith("#"))
        counts["files"] += 1
        counts["lines"] += code_lines
        counts["largest"] = max(counts["largest"], code_lines)
        hits += [
            _Hit("long_lines", path, number, text.strip())
            for number, text in enumerate(lines, 1)
            if len(text) > line_length
        ]
        try:
            trees[path] = ast.parse(source)
        except SyntaxError:
            counts["unparsed"] += 1

    guard_helpers = {node.name for tree in trees.values() for node in tree.body if _is_guard_helper(node)}
    functions = []
    for path, tree in trees.items():
        lines = sources[path].splitlines()
        counts["raises"] += sum(isinstance(node, ast.Raise) for node in ast.walk(tree))
        functions += _functions(path, tree, lines)
        library = not (path.startswith("scripts/") or _has_main_guard(tree))
        visitor = _SignalVisitor(path, lines, library=library, guard_helpers=guard_helpers)
        visitor.visit(tree)
        hits += visitor.hits
        if _is_entry_point(path) and not _USAGE.search(ast.get_docstring(tree) or ""):
            line = tree.body[0].lineno if ast.get_docstring(tree) is not None else 1
            hits.append(_Hit("no_usage", path, line, lines[line - 1].strip() if lines else ""))
        for node, owner in _public_api(tree):
            text = lines[node.lineno - 1].strip()
            docstring = ast.get_docstring(node)
            if docstring is None:
                hits.append(_Hit("undocumented", path, node.lineno, text))
            if isinstance(node, ast.ClassDef):
                continue
            parameters = _parameters(node, is_method=owner is not None)
            if docstring is not None and len(parameters) > 1 and "Args:" not in docstring:
                if not _is_cli_callback(node):
                    hits.append(_Hit("no_args", path, node.lineno, text))
            if node.returns is None or any(parameter.annotation is None for parameter in parameters):
                hits.append(_Hit("unannotated", path, node.lineno, text))

    copies, copy_hits = _copies(functions)
    hits += copy_hits
    repeated = {key: places for key, places in settings.items() if len({path for path, _ in places}) > 1}
    for key, places in repeated.items():
        for place in places:
            others = ", ".join(f"{other}:{number}" for other, number in places if (other, number) != place)
            hits.append(_Hit("repeated_settings", *place, f"{key}   ≈ {others}"))
    counts.update(hit.signal for hit in hits if hit.signal not in {"copies", "repeated_settings"})
    counts["copies"] = copies
    counts["repeated_settings"] = sum(len(places) - 1 for places in repeated.values())
    return counts, hits


def _is_entry_point(path: str) -> bool:
    """Whether a file is an entry point that needs a `Usage:` block: a file under `scripts/` not named `_*`."""
    return path.startswith("scripts/") and not PurePosixPath(path).name.startswith("_")


def _shell_header(lines: list[str]) -> str:
    """Return the text of a shell script's leading comment block, shebang included, without the `#` marks."""
    header = []
    for line in lines:
        if line.strip() and not line.startswith("#"):
            break
        header.append(line.lstrip("#"))
    return "\n".join(header)


def _is_distinctive(key: str, value: str) -> bool:
    """Whether a repeated `key: value` setting is a second source rather than shared structure or a coincidence.

    A `_target_` names a class that each alternative of a config group builds, and an interpolation such as
    `${model.name}` already points at one source; reading the same environment variable twice still counts.
    """
    if key == "_target_" or value in _TRIVIAL_SETTINGS or len(value) < _MIN_SETTING_CHARS:
        return False
    return not value.startswith("${") or "oc.env:" in value


def _is_guard_helper(node: ast.stmt) -> bool:
    """Whether a module-level function only raises when the condition it was passed fails, as `require` does."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    if not (
        len(body) == 1
        and isinstance(body[0], ast.If)
        and not body[0].orelse
        and len(body[0].body) == 1
        and isinstance(body[0].body[0], ast.Raise)
    ):
        return False
    parameters = {parameter.arg for parameter in _parameters(node, is_method=False)}
    return any(isinstance(name, ast.Name) and name.id in parameters for name in ast.walk(body[0].test))


# ------------------------------------------------------------------
# Copied code
# ------------------------------------------------------------------


def _functions(path: str, tree: ast.Module, lines: list[str]) -> list[_Function]:
    """Describe every function in a module, methods and nested functions included, for copy detection."""
    top_level = {id(node) for node in tree.body}
    functions = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        local = _local_names(node)
        windows = []
        for block in _statement_lists(body):
            shapes = [(_shape(statement, local), sum(1 for _ in ast.walk(statement))) for statement in block]
            for start in range(len(block) - _BLOCK_STATEMENTS + 1):
                window = shapes[start : start + _BLOCK_STATEMENTS]
                if sum(size for _, size in window) >= _MIN_BLOCK_NODES:
                    line = block[start].lineno
                    windows.append((line, lines[line - 1].strip(), "\n".join(shape for shape, _ in window)))
        functions.append(
            _Function(
                path=path,
                line=node.lineno,
                name=node.name,
                text=lines[node.lineno - 1].strip(),
                top_level=id(node) in top_level,
                dump=ast.dump(ast.Module(body=body, type_ignores=[]), annotate_fields=False),
                kinds=tuple(type(child).__name__ for statement in body for child in ast.walk(statement)),
                windows=tuple(windows),
            )
        )
    return functions


def _statement_lists(body: list[ast.stmt]) -> Iterator[list[ast.stmt]]:
    """Yield a function body and the statement lists nested in it, skipping nested functions and classes."""
    pending = [body]
    while pending:
        statements = pending.pop()
        yield statements
        for statement in statements:
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for _, value in ast.iter_fields(statement):
                if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                    pending.append(value)
            pending += [child.body for child in ast.iter_child_nodes(statement) if isinstance(child, ast.ExceptHandler)]


def _local_names(function: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Names a function binds itself, which a copy is free to rename."""
    names = set()
    for node in ast.walk(function):
        if isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def _shape(node: object, local: set[str]) -> str:
    """Dump a node with the names its function binds blanked, so copies that rename locals still match."""
    if isinstance(node, ast.Name):
        return "_" if node.id in local else node.id
    if isinstance(node, ast.arg):
        return "_"
    if isinstance(node, list):
        return f"[{','.join(_shape(item, local) for item in node)}]"
    if isinstance(node, ast.AST):
        fields = (_shape(value, local) for name, value in ast.iter_fields(node) if name not in {"ctx", "type_comment"})
        return f"{type(node).__name__}({','.join(fields)})"
    return repr(node)


def _copies(functions: list[_Function]) -> tuple[int, list[_Hit]]:
    """Group functions that copy each other, whole or in part, and point at where each copy starts.

    A whole copy is a module-level function with the same body as another, or the same name and a similar body;
    functions that only share a name, such as the `run` of parallel stage modules, stay apart. A partial copy shares a
    block of statements with another function once the names each binds are ignored.

    Returns:
        The number of extra copies, and one hit per copy.
    """

    def find(parent: list[int], index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    # 1. Whole module-level functions
    whole = list(range(len(functions)))
    candidates = [
        index
        for index, function in enumerate(functions)
        if function.top_level and len(function.kinds) >= _MIN_COPY_NODES
    ]
    by_dump = defaultdict(list)
    by_name = defaultdict(list)
    for index in candidates:
        by_dump[functions[index].dump].append(index)
        by_name[functions[index].name].append(index)
    for indices in by_dump.values():
        for index in indices[1:]:
            whole[find(whole, index)] = find(whole, indices[0])
    for indices in by_name.values():
        for position, first in enumerate(indices):
            for second in indices[position + 1 :]:
                matcher = SequenceMatcher(None, functions[first].kinds, functions[second].kinds)
                if matcher.quick_ratio() >= _SIMILAR and matcher.ratio() >= _SIMILAR:
                    whole[find(whole, second)] = find(whole, first)
    sizes = Counter(find(whole, index) for index in candidates)
    anchors = {
        index: (functions[index].line, functions[index].text)
        for index in candidates
        if sizes[find(whole, index)] > 1
    }

    # 2. Blocks shared by functions that aren't whole copies of each other
    combined = [find(whole, index) for index in range(len(functions))]
    by_window = defaultdict(list)
    for index, function in enumerate(functions):
        for line, text, shape in function.windows:
            by_window[shape].append((index, line, text))
    for places in by_window.values():
        first, *rest = places
        for place in rest:
            if find(whole, place[0]) == find(whole, first[0]):
                continue
            for index, line, text in (first, place):
                if index not in anchors or line < anchors[index][0]:
                    anchors[index] = (line, text)
            combined[find(combined, place[0])] = find(combined, first[0])

    groups = defaultdict(list)
    for index in anchors:
        groups[find(combined, index)].append(index)
    hits = []
    for members in groups.values():
        for member in members:
            others = ", ".join(f"{functions[other].path}:{anchors[other][0]}" for other in members if other != member)
            line, text = anchors[member]
            hits.append(_Hit("copies", functions[member].path, line, f"{text}   ≈ {others}"))
    return sum(len(members) - 1 for members in groups.values()), hits


# ------------------------------------------------------------------
# Signals within a module
# ------------------------------------------------------------------


class _SignalVisitor(ast.NodeVisitor):
    """Find the signals a module shows on its own.

    Notes:
        `getattr(self, name, default)` doesn't count as a fallback read: it is the usual guard for cleanup after a
        partial setup.
    """

    def __init__(self, path: str, lines: list[str], *, library: bool, guard_helpers: set[str]) -> None:
        self.path = path
        self.lines = lines
        self.library = library
        self.guard_helpers = guard_helpers
        self.depth = 0  # functions enclosing the current node
        self.hits = []

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.depth += 1
        self.generic_visit(node)
        self.depth -= 1

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node.name.endswith("Config"):
            self.hits += [
                _Hit("constant_fields", self.path, field.lineno, self.lines[field.lineno - 1].strip())
                for field in node.body
                if isinstance(field, ast.AnnAssign) and _single_value(field.annotation)
            ]
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import | ast.ImportFrom) -> None:
        if self.library and self.depth and not self._has_comment(node.lineno):
            self._hit("local_imports", node)

    visit_ImportFrom = visit_Import

    def visit_Assert(self, node: ast.Assert) -> None:
        self._hit("asserts", node)
        self.generic_visit(node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        operand = node.operand
        if isinstance(node.op, ast.Not) and isinstance(operand, ast.UnaryOp) and isinstance(operand.op, ast.Not):
            self._hit("guards", node)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        caught = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
        if any(exception is None or _dotted(exception) in {"Exception", "BaseException"} for exception in caught):
            self._hit("broad_excepts", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        callee = name.rpartition(".")[2]
        receiver = name.rpartition(".")[0].rpartition(".")[2]
        if (
            (name == "getattr" and len(node.args) == 3 and _dotted(node.args[0]) != "self")
            or (callee == "get" and node.args and _CONFIG_NAME.search(receiver))
            or (name in {"os.environ.get", "os.getenv"} and len(node.args) == 2)
        ):
            self._hit("fallbacks", node)
        if callee in self.guard_helpers:
            self._hit("guards", node)
        if callee in _PATH_LOADERS or name == "exec":
            self._hit("path_imports", node)
        if self.library and name == "print":
            self._hit("prints", node)
        if self.library and (name in _SIDE_EFFECT_CALLS or callee in _SIDE_EFFECT_ATTRIBUTES):
            self._hit("side_effects", node)
        self.generic_visit(node)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        """Flag `config.value if x is None else x`: a second source for one value."""
        test = node.test
        if (
            isinstance(test, ast.Compare)
            and isinstance(test.ops[0], (ast.Is, ast.IsNot))
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value is None
            and any(_CONFIG_NAME.search(_dotted(branch)) for branch in (node.body, node.orelse))
        ):
            self._hit("fallbacks", node)
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        """Flag `row.get(key, "test") == "test"`: a check that passes when the key is missing."""
        operands = [node.left, *node.comparators]
        defaults = [
            operand.args[1].value
            for operand in operands
            if isinstance(operand, ast.Call)
            and isinstance(operand.func, ast.Attribute)
            and operand.func.attr == "get"
            and len(operand.args) == 2
            and isinstance(operand.args[1], ast.Constant)
        ]
        constants = [operand.value for operand in operands if isinstance(operand, ast.Constant)]
        equality = any(isinstance(op, (ast.Eq, ast.Is)) for op in node.ops)
        if equality and any(default in constants for default in defaults):
            self._hit("fallbacks", node)
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        if isinstance(node.op, ast.Or) and _CONFIG_NAME.search(_dotted(node.values[0])):
            self._hit("fallbacks", node)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        targets = node.targets
        if self.library and any(isinstance(t, ast.Subscript) and _dotted(t.value) == "os.environ" for t in targets):
            self._hit("side_effects", node)
        self.generic_visit(node)

    def _hit(self, signal: str, node: ast.expr | ast.stmt | ast.excepthandler) -> None:
        self.hits.append(_Hit(signal, self.path, node.lineno, self.lines[node.lineno - 1].strip()))

    def _has_comment(self, line: int) -> bool:
        """Whether a statement carries a comment on its own line or the line before."""
        return "#" in self.lines[line - 1] or (line > 1 and self.lines[line - 2].lstrip().startswith("#"))


def _dotted(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        owner = _dotted(node.value)
        return f"{owner}.{node.attr}" if owner else node.attr
    return ""


def _single_value(annotation: ast.expr) -> bool:
    """Whether a type admits one value: a one-value `Literal`, or a fixed-length tuple of them."""
    if not isinstance(annotation, ast.Subscript):
        return False
    container = _dotted(annotation.value).rpartition(".")[2]
    elements = annotation.slice.elts if isinstance(annotation.slice, ast.Tuple) else [annotation.slice]
    if container == "Literal":
        return len(elements) == 1
    return container in {"tuple", "Tuple"} and all(_single_value(element) for element in elements)


def _has_main_guard(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and _dotted(node.test.left) == "__name__"
        and any(isinstance(value, ast.Constant) and value.value == "__main__" for value in node.test.comparators)
        for node in tree.body
    )


# ------------------------------------------------------------------
# Public API
# ------------------------------------------------------------------


def _public_api(tree: ast.Module) -> list[tuple[ast.AST, ast.ClassDef | None]]:
    """List public module-level functions and classes, and the public methods of public classes, with their owner."""
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    api = []
    for node in tree.body:
        if not isinstance(node, definitions) or node.name.startswith("_") or _is_overload(node):
            continue
        api.append((node, None))
        if isinstance(node, ast.ClassDef):
            api += [
                (member, node)
                for member in node.body
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                and not member.name.startswith("_")
                and not _is_overload(member)
            ]
    return api


def _is_overload(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> bool:
    return any(_dotted(decorator).endswith(("overload", ".setter", ".deleter")) for decorator in node.decorator_list)


def _is_cli_callback(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether Click turns the function's docstring into help text, which has no `Args:` section."""
    return any(
        _dotted(decorator.func if isinstance(decorator, ast.Call) else decorator).rpartition(".")[2] in _CLI_DECORATORS
        for decorator in node.decorator_list
    )


def _parameters(node: ast.FunctionDef | ast.AsyncFunctionDef, *, is_method: bool) -> list[ast.arg]:
    """List the parameters a caller passes, leaving out `self` or `cls`."""
    arguments = node.args
    parameters = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    static = any(_dotted(decorator) == "staticmethod" for decorator in node.decorator_list)
    if is_method and not static:
        parameters = parameters[1:]
    return parameters + [parameter for parameter in (arguments.vararg, arguments.kwarg) if parameter is not None]


# ------------------------------------------------------------------
# Rendering
# ------------------------------------------------------------------


def _render_board(base: Counter[str] | None, now: Counter[str], *, base_ref: str | None, line_length: int) -> str:
    rows = [("lines", "Production lines", ""), ("largest", "Largest module", ""), ("raises", "raise statements", "")]
    rows += [(key, _label(key, line_length), rule) for key, (_, rule) in _SIGNALS.items()]
    if base is None:
        output = [f"  kmc gain   working tree · {now['files']} production files", ""]
        output += [f"  {label:<34}{now[key]:>8,}   {rule}" for key, label, rule in rows]
    else:
        output = [f"  kmc gain   {base_ref} → working tree · {base['files']} → {now['files']} production files", ""]
        output.append(f"  {'':<34}{'base':>8}{'now':>8}")
        output += [
            f"  {label:<34}{base[key]:>8,}{now[key]:>8,}   {_change(base[key], now[key]):<30}{rule}"
            for key, label, rule in rows
        ]
    if now["unparsed"] or (base is not None and base["unparsed"]):
        unparsed = now["unparsed"] if base is None else f"{base['unparsed']} → {now['unparsed']}"
        output.append(f"  {'Python files that failed to parse':<34}{unparsed:>8}")
    output += ["", "  Signals from a static scan; tests, examples, vendored, and Ruff-excluded paths are left out."]
    return "\n".join(line.rstrip() for line in output)


def _render_locations(hits: list[_Hit], *, scope: str, line_length: int) -> str:
    output = [f"  kmc scan   {scope} · {len(hits)} signals"]
    for key, (_, rule) in _SIGNALS.items():
        found = sorted((hit for hit in hits if hit.signal == key), key=lambda hit: (hit.path, hit.line))
        if found:
            output += ["", f"  {rule} · {_label(key, line_length)} ({len(found)})"]
            output += [f"    {hit.path}:{hit.line}   {hit.text[:100]}" for hit in found]
    output += ["", "  Signals, not verdicts: confirm each one against the rule before acting on it."]
    return "\n".join(output)


def _label(key: str, line_length: int) -> str:
    return f"Lines over {line_length} chars" if key == "long_lines" else _SIGNALS[key][0]


def _change(before: int, after: int) -> str:
    if before == 0:
        return "" if after == 0 else f"{'':<{_BAR_WIDTH}}   ▲ +{after:,}"
    filled = round(_BAR_WIDTH * min(after / before, 1))
    bar = "█" * filled + "·" * (_BAR_WIDTH - filled)
    if after == before:
        return f"{bar}   ="
    arrow = "▼" if after < before else "▲"
    return f"{bar}   {arrow} {abs(after - before) / before:.0%}"


if __name__ == "__main__":
    main()
