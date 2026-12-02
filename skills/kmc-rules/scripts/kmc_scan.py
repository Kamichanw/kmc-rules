"""Scan a repository's production Python code for kmc-rules signals: print a scoreboard, or where each signal is."""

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

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11 has no tomllib
    tomllib = None

# Signal key → (scoreboard label, the kmc-rules rule it points to).
_SIGNALS = {
    "copies": ("Copied functions", "Reuse before adding"),
    "fallbacks": ("Fallback reads", "Read required values directly"),
    "asserts": ("assert statements", "Don't guard against your own code"),
    "broad_excepts": ("Broad except", "Let failures surface"),
    "prints": ("print in library code", "Log what informs a decision"),
    "side_effects": ("Library side effects", "Keep process-wide state at the entry point"),
    "undocumented": ("Public API without docstring", "Document the contract, not the implementation"),
    "unannotated": ("Public functions not fully typed", "Mark visibility by production use"),
    "long_lines": ("Long lines", "Style"),
}
_SKIPPED_DIRS = {"tests", "test", "third_party", "vendor", "venv", "site-packages", "build", "dist", "node_modules"}
_CONFIG_SUFFIXES = (".yaml", ".yml")
_ENV_FALLBACK = re.compile(r"\$\{oc\.env:[^,}]+,")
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
    "exec",
}
_SIDE_EFFECT_ATTRIBUTES = {
    "putenv",
    "unsetenv",
    "set_start_method",
    "set_num_threads",
    "set_default_dtype",
    "use_deterministic_algorithms",
    "run_path",
    "run_module",
}
_BAR_WIDTH = 20
_MIN_COPY_NODES = 20  # smaller functions, such as a Click group stub, aren't worth merging
_SIMILAR = 0.75


@dataclass(frozen=True)
class _Hit:
    signal: str
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class _Definition:
    path: str
    line: int
    name: str
    text: str
    dump: str
    kinds: tuple[str, ...]


def main() -> None:
    """Scan the working tree, then print the scoreboard or the signal locations the options ask for."""
    parser = argparse.ArgumentParser(description=__doc__)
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
    """Keep production Python files and checked-in YAML configuration, leaving out tests and vendored code."""
    parts = PurePosixPath(path).parts
    if not parts or any(part.startswith(".") or part in _SKIPPED_DIRS for part in parts[:-1]):
        return False
    if any(fnmatch(path, pattern) or fnmatch(path, f"{pattern}/*") or pattern in parts for pattern in excludes):
        return False
    name = parts[-1]
    if name.endswith(_CONFIG_SUFFIXES):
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
        the largest module), and `unparsed` (Python files that failed to parse); and the hits. For copied
        functions, the count is the number of extra copies and the hits are every copy.
    """
    counts = Counter()
    hits = []
    definitions = []
    for path, source in sources.items():
        lines = source.splitlines()
        if path.endswith(_CONFIG_SUFFIXES):
            hits += [
                _Hit("fallbacks", path, number, text.strip())
                for number, text in enumerate(lines, 1)
                if _ENV_FALLBACK.search(text)
            ]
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
            tree = ast.parse(source)
        except SyntaxError:
            counts["unparsed"] += 1
            continue
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = node.body[1:] if ast.get_docstring(node) is not None else node.body
            kinds = tuple(type(child).__name__ for statement in body for child in ast.walk(statement))
            if len(kinds) >= _MIN_COPY_NODES:
                dump = ast.dump(ast.Module(body=body, type_ignores=[]), annotate_fields=False)
                definitions.append(
                    _Definition(path, node.lineno, node.name, lines[node.lineno - 1].strip(), dump, kinds)
                )
        visitor = _SignalVisitor(path, lines, library=not (path.startswith("scripts/") or _has_main_guard(tree)))
        visitor.visit(tree)
        hits += visitor.hits
        for node, owner in _public_api(tree):
            text = lines[node.lineno - 1].strip()
            if ast.get_docstring(node) is None:
                hits.append(_Hit("undocumented", path, node.lineno, text))
            if not isinstance(node, ast.ClassDef) and not _fully_annotated(node, is_method=owner is not None):
                hits.append(_Hit("unannotated", path, node.lineno, text))
    copied = _copy_groups(definitions)
    for group in copied:
        for definition in group:
            others = ", ".join(f"{other.path}:{other.line}" for other in group if other is not definition)
            hits.append(_Hit("copies", definition.path, definition.line, f"{definition.text}   ≈ {others}"))
    counts.update(hit.signal for hit in hits if hit.signal != "copies")
    counts["copies"] = sum(len(group) - 1 for group in copied)
    return counts, hits


def _copy_groups(definitions: list[_Definition]) -> list[list[_Definition]]:
    """Group module-level functions that copy each other: the same body, or the same name and a similar body.

    Functions that only share a name, such as the `run` of parallel stage modules, stay apart.
    """
    parent = list(range(len(definitions)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    by_dump = defaultdict(list)
    by_name = defaultdict(list)
    for index, definition in enumerate(definitions):
        by_dump[definition.dump].append(index)
        by_name[definition.name].append(index)
    for indices in by_dump.values():
        for index in indices[1:]:
            parent[root(index)] = root(indices[0])
    for indices in by_name.values():
        for position, first in enumerate(indices):
            for second in indices[position + 1 :]:
                matcher = SequenceMatcher(None, definitions[first].kinds, definitions[second].kinds)
                if matcher.quick_ratio() >= _SIMILAR and matcher.ratio() >= _SIMILAR:
                    parent[root(second)] = root(first)
    groups = defaultdict(list)
    for index, definition in enumerate(definitions):
        groups[root(index)].append(definition)
    return [group for group in groups.values() if len(group) > 1]


class _SignalVisitor(ast.NodeVisitor):
    """Find asserts, broad excepts, fallback reads, and, in library code, prints and process-wide side effects.

    Notes:
        `getattr(self, name, default)` doesn't count as a fallback read: it is the usual guard for cleanup after a
        partial setup.
    """

    def __init__(self, path: str, lines: list[str], *, library: bool) -> None:
        self.path = path
        self.lines = lines
        self.library = library
        self.hits = []

    def visit_Assert(self, node: ast.Assert) -> None:
        self._hit("asserts", node)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        caught = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
        if any(exception is None or _dotted(exception) in {"Exception", "BaseException"} for exception in caught):
            self._hit("broad_excepts", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        receiver = name.rpartition(".")[0].rpartition(".")[2]
        if (
            (name == "getattr" and len(node.args) == 3 and _dotted(node.args[0]) != "self")
            or (name.endswith(".get") and node.args and _CONFIG_NAME.search(receiver))
            or (name in {"os.environ.get", "os.getenv"} and len(node.args) == 2)
        ):
            self._hit("fallbacks", node)
        if self.library and name == "print":
            self._hit("prints", node)
        if self.library and (name in _SIDE_EFFECT_CALLS or name.rpartition(".")[2] in _SIDE_EFFECT_ATTRIBUTES):
            self._hit("side_effects", node)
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


def _dotted(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        owner = _dotted(node.value)
        return f"{owner}.{node.attr}" if owner else node.attr
    return ""


def _has_main_guard(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and _dotted(node.test.left) == "__name__"
        and any(isinstance(value, ast.Constant) and value.value == "__main__" for value in node.test.comparators)
        for node in tree.body
    )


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


def _fully_annotated(node: ast.FunctionDef | ast.AsyncFunctionDef, *, is_method: bool) -> bool:
    arguments = node.args
    parameters = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    static = any(_dotted(decorator) == "staticmethod" for decorator in node.decorator_list)
    if is_method and not static:
        parameters = parameters[1:]
    parameters += [parameter for parameter in (arguments.vararg, arguments.kwarg) if parameter is not None]
    return node.returns is not None and all(parameter.annotation is not None for parameter in parameters)


# ------------------------------------------------------------------
# Rendering
# ------------------------------------------------------------------


def _render_board(base: Counter[str] | None, now: Counter[str], *, base_ref: str | None, line_length: int) -> str:
    rows = [("lines", "Production lines", ""), ("largest", "Largest module", "")]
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
    output += ["", "  Signals from a static scan; tests, vendored, and Ruff-excluded paths are left out."]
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
