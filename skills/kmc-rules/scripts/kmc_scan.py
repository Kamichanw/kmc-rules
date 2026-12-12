"""Scan a repository's production code for kmc-rules signals: print a scoreboard, or where each signal is.

Usage:
    cd my-repo
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --base HEAD~5     # scoreboard against 5 commits ago
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --locations       # where each signal is
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --changed main    # signals on lines changed since main
    python3 ../kmc-rules/skills/kmc-rules/scripts/kmc_scan.py --records         # check outputs/ and docs/ records
"""

from __future__ import annotations

import argparse
import ast
import datetime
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
    "repeated_settings": ("Settings repeated across configs", "Keep configuration in one place"),
    "config_defaults": ("Config defaults in Python", "Keep configuration in one place"),
    "env_drift": ("Env / .env.example drift", "Keep environment variables in .env"),
    "asserts": ("assert statements", "Don't guard against your own code"),
    "broad_excepts": ("Broad except", "Let failures surface"),
    "side_effects": ("Library side effects", "Keep process-wide state at the entry point"),
    "example_imports": ("Imports from examples/", "Group directories by role"),
    "undocumented": ("Public API without docstring", "Document the contract, not the implementation"),
    "no_usage": ("Entry points without Usage", "Start each entry point with its usage"),
    "unannotated": ("Public functions not fully typed", "Mark visibility by production use"),
    "long_lines": ("Long lines", "Format and lint with Ruff"),
}
_RECORD_RULES = (
    "Name outputs by what they contain",
    "Keep one work-memory file per week",
    "Keep docs/status.md current",
)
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
_NON_TEST_SKIPPED_DIRS = _SKIPPED_DIRS - {"tests", "test"}
_CONFIG_SUFFIXES = (".yaml", ".yml")
_CONFIG_DIRS = {"configs", "config", "conf"}
_SHELL_SUFFIX = ".sh"
_USAGE = re.compile(r"^\s*Usage:\s*\S", re.MULTILINE)  # a `Usage:` line followed by a command
_ENV_FALLBACK = re.compile(r"\$\{oc\.env:[^,}]+,")
_OC_ENV = re.compile(r"\$\{oc\.env:([A-Za-z_][A-Za-z0-9_]*)")
_ENV_EXAMPLE_VAR = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
_ENV_EXAMPLE_COMMENT_VAR = re.compile(r"^#\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=")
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
    "load_dotenv",
    "putenv",
    "unsetenv",
    "set_start_method",
    "set_num_threads",
    "set_default_dtype",
    "use_deterministic_algorithms",
}
_SYSTEM_ENV_VARS = {
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "PWD",
    "SHELL",
    "TERM",
    "TMPDIR",
    "TEMP",
    "TMP",
    "LANG",
    "PYTHONPATH",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
    "CUDA_VISIBLE_DEVICES",
    "NVIDIA_VISIBLE_DEVICES",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "TOKENIZERS_PARALLELISM",
    "RANK",
    "LOCAL_RANK",
    "WORLD_SIZE",
    "NODE_RANK",
    "GROUP_RANK",
    "MASTER_ADDR",
    "MASTER_PORT",
    "CI",
    "GITHUB_ACTIONS",
}
_SYSTEM_ENV_PREFIXES = ("LC_", "SLURM_", "PBS_", "NCCL_", "CUBLAS_", "PYTORCH_", "TORCH_", "XDG_")
_BAR_WIDTH = 20
_MIN_COPY_NODES = 20  # smaller functions, such as a Click group stub, aren't worth merging
_SIMILAR = 0.75
_BLOCK_STATEMENTS = 3
_MIN_BLOCK_NODES = 40  # smaller blocks, such as opening and reading one file, repeat by convention
_TIMESTAMP_DIR = re.compile(
    r"^(?:"
    r"20\d{2}[-_]?(?:0[1-9]|1[0-2])[-_]?(?:0[1-9]|[12]\d|3[01])"
    r"(?:[-_T]?(?:[01]\d|2[0-3])[-_:]?[0-5]\d[-_:]?[0-5]\dZ?)?"
    r"|\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[-_T](?:[01]\d|2[0-3])[-_:]?[0-5]\d[-_:]?[0-5]\dZ?"
    r"|(?:[01]\d|2[0-3])[-_:][0-5]\d[-_:][0-5]\dZ?"
    r")$",
    re.IGNORECASE,
)
_SESSION_DIR = re.compile(r"^(?:session|turn)[-_]?\d*$", re.IGNORECASE)
_WEEKLY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_ENTRY_HEADER = re.compile(r"^###\s+(\d{4}-\d{2}-\d{2})\b")
_MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)")
_WORK_MEMORY_REF = re.compile(r"work-memory/(\d{4}-\d{2}-\d{2}\.md)")
_WEEKLY_INDEX_HEADING = re.compile(r"memory|weekly|index|记忆|周报|索引", re.IGNORECASE)
_STATUS_LABELS = {"settled", "provisional", "rejected", "retracted", "superseded"}
_STATUS_FIELD = re.compile(r"^\*\*(?:Status|状态)\b[^*]*\*\*\s*(.*)")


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
    parser.add_argument(
        "--records",
        action="store_true",
        help="Check outputs/ and docs/ against records.md rules.",
    )
    args = parser.parse_args()

    repo = Path(_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    if args.records:
        print(_render_records(_scan_records(repo)))
        return

    line_length, excludes = _ruff_settings(repo)
    script_modules = _project_script_modules(repo)
    paths = _git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    now_sources = {
        path: (repo / path).read_text(encoding="utf-8", errors="replace")
        for path in paths
        if _is_scanned(path, excludes) and (repo / path).is_file()
    }
    now_tests = {
        path: (repo / path).read_text(encoding="utf-8", errors="replace")
        for path in paths
        if _is_test_py(path, excludes) and (repo / path).is_file()
    }
    now, hits = _scan(
        now_sources,
        line_length,
        test_sources=now_tests,
        script_modules=script_modules,
        has_env_file=(repo / ".env").is_file(),
    )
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
            base_tests = _read_at_ref(repo, args.base, [path for path in base_paths if _is_test_py(path, excludes)])
            base, _ = _scan(base_sources, line_length, test_sources=base_tests, script_modules=script_modules)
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


def _project_script_modules(repo: Path) -> set[str]:
    """Return dotted module names declared as `[project.scripts]` entry points in `pyproject.toml`."""
    path = repo / "pyproject.toml"
    if tomllib is None or not path.is_file():
        return set()
    scripts = tomllib.loads(path.read_text(encoding="utf-8")).get("project", {}).get("scripts", {})
    return {
        target.split(":", 1)[0].strip() for target in scripts.values() if isinstance(target, str) and target.strip()
    }


def _is_scanned(path: str, excludes: list[str]) -> bool:
    """Keep production Python, shell entry points, YAML, and root env files; skip tests and vendored code."""
    parts = PurePosixPath(path).parts
    if not parts:
        return False
    name = parts[-1]
    if len(parts) == 1 and name in {".env", ".env.example"}:
        return True
    if any(part.startswith(".") or part in _SKIPPED_DIRS for part in parts[:-1]):
        return False
    if any(fnmatch(path, pattern) or fnmatch(path, f"{pattern}/*") or pattern in parts for pattern in excludes):
        return False
    if name.endswith(_CONFIG_SUFFIXES) or (name.endswith(_SHELL_SUFFIX) and _is_entry_point(path)):
        return True
    return name.endswith(".py") and not (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def _is_test_py(path: str, excludes: list[str]) -> bool:
    """Whether a path is a Python test file checked only for disallowed imports from `examples/`."""
    parts = PurePosixPath(path).parts
    if not parts or not parts[-1].endswith(".py"):
        return False
    if any(part.startswith(".") or part in _NON_TEST_SKIPPED_DIRS for part in parts[:-1]):
        return False
    if any(fnmatch(path, pattern) or fnmatch(path, f"{pattern}/*") or pattern in parts for pattern in excludes):
        return False
    name = parts[-1]
    return any(part in {"tests", "test"} for part in parts[:-1]) or (
        name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"
    )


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


def _scan(
    sources: dict[str, str],
    line_length: int,
    *,
    test_sources: dict[str, str] | None = None,
    script_modules: set[str] | None = None,
    has_env_file: bool = False,
) -> tuple[Counter[str], list[_Hit]]:
    """Find every signal in the given files.

    Args:
        sources: File contents keyed by repository-relative path.
        line_length: Longest line that doesn't count as long.
        test_sources: Optional Python test file contents checked only for disallowed `examples/` imports.

    Returns:
        The counts per signal, plus `files` (Python files scanned), `lines` (code lines), `largest` (code lines in
        the largest module), and `unparsed` (Python files that failed to parse); and the hits. For copied code and
        repeated settings, the count is the number of extra copies and the hits are every copy.
    """
    counts = Counter()
    hits = []
    settings = defaultdict(list)
    yaml_env_refs: list[tuple[str, str, int, str]] = []
    target_names: set[str] = set()
    declared_env: set[str] = set()
    has_env_example = False
    trees = {}
    for path, source in sources.items():
        if path == ".env":
            has_env_file = True
            hits.append(_Hit("env_drift", ".env", 1, ".env is tracked or not git-ignored"))
            continue
        if path == ".env.example":
            has_env_example = True
            for line in source.splitlines():
                stripped = line.strip()
                if match := (_ENV_EXAMPLE_VAR.match(stripped) or _ENV_EXAMPLE_COMMENT_VAR.match(stripped)):
                    declared_env.add(match[1])
            continue
        lines = source.splitlines()
        if path.endswith(_CONFIG_SUFFIXES):
            in_config_dir = bool(_CONFIG_DIRS.intersection(PurePosixPath(path).parts[:-1]))
            for number, text in enumerate(lines, 1):
                if _ENV_FALLBACK.search(text):
                    hits.append(_Hit("fallbacks", path, number, text.strip()))
                for match in _OC_ENV.finditer(text):
                    yaml_env_refs.append((match[1], path, number, text.strip()))
                setting = _SETTING.match(text)
                if not setting:
                    continue
                key, value = setting.groups()
                if in_config_dir and key == "_target_":
                    target_names.add(value.strip().strip("'\"").rpartition(".")[2])
                if in_config_dir and _is_distinctive(key, value):
                    settings[f"{key}: {value}"].append((path, number))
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

    imported_by = _importers_by_module(trees)
    functions = []
    py_env_refs: list[tuple[str, str, int, str]] = []
    dotenv_place: tuple[str, int] | None = None
    for path, tree in trees.items():
        lines = sources[path].splitlines()
        functions += _functions(path, tree, lines)
        module_names = _module_names(path)
        is_imported = any(imported_by[name] - {path} for name in module_names)
        is_script_module = bool(script_modules and (module_names & script_modules))
        library = not (path.startswith("scripts/") or is_script_module or (_has_main_guard(tree) and not is_imported))
        visitor = _SignalVisitor(path, lines, library=library, target_names=target_names)
        visitor.visit(tree)
        hits += visitor.hits
        py_env_refs += visitor.env_refs
        if dotenv_place is None and visitor.dotenv_line is not None:
            dotenv_place = (path, visitor.dotenv_line)
        if (_is_entry_point(path) or is_script_module) and not _USAGE.search(ast.get_docstring(tree) or ""):
            line = tree.body[0].lineno if ast.get_docstring(tree) is not None else 1
            hits.append(_Hit("no_usage", path, line, lines[line - 1].strip() if lines else ""))
        for node, owner in _public_api(tree):
            text = lines[node.lineno - 1].strip()
            if ast.get_docstring(node) is None:
                hits.append(_Hit("undocumented", path, node.lineno, text))
            if isinstance(node, ast.ClassDef):
                continue
            parameters = _parameters(node, is_method=owner is not None)
            if node.returns is None or any(parameter.annotation is None for parameter in parameters):
                hits.append(_Hit("unannotated", path, node.lineno, text))

    for path, source in (test_sources or {}).items():
        try:
            test_tree = ast.parse(source)
        except SyntaxError:
            continue
        hits += _example_import_hits(path, test_tree, source.splitlines())

    hits += _env_drift_hits(
        declared_env, has_env_example, yaml_env_refs, py_env_refs, dotenv_place, has_env_file=has_env_file
    )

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


def _module_names(path: str) -> set[str]:
    """Return the dotted module names another file can import `path` by, under flat or `src/` layouts."""
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    if not parts:
        return set()
    names = {".".join(parts)}
    if parts[0] == "src" and len(parts) > 1:
        names.add(".".join(parts[1:]))
    return names


def _importers_by_module(trees: dict[str, ast.Module]) -> dict[str, set[str]]:
    """Map each imported dotted module name to the production file paths that import it."""
    importers: dict[str, set[str]] = defaultdict(set)
    for path, tree in trees.items():
        package_parts = list(PurePosixPath(path).parent.parts)
        if package_parts and package_parts[0] == "src":
            package_parts = package_parts[1:]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    importers[alias.name].add(path)
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    importers[node.module].add(path)
                    for alias in node.names:
                        importers[f"{node.module}.{alias.name}"].add(path)
                elif node.level > 0:
                    base = package_parts[: max(0, len(package_parts) - (node.level - 1))]
                    prefix = [*base, *node.module.split(".")] if node.module else base
                    if prefix:
                        importers[".".join(prefix)].add(path)
                    for alias in node.names:
                        importers[".".join([*prefix, alias.name])].add(path)
    return importers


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
        index: (functions[index].line, functions[index].text) for index in candidates if sizes[find(whole, index)] > 1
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

    def __init__(self, path: str, lines: list[str], *, library: bool, target_names: set[str]) -> None:
        self.path = path
        self.lines = lines
        self.library = library
        self.target_names = target_names
        self.dotenv_line: int | None = None
        self.env_refs: list[tuple[str, str, int, str]] = []
        self.hits: list[_Hit] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node.name in self.target_names:
            for field in node.body:
                if not (isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)):
                    continue
                name = field.target.id
                base = field.annotation.value if isinstance(field.annotation, ast.Subscript) else field.annotation
                is_classvar = _dotted(base).rpartition(".")[2] == "ClassVar"
                if name.startswith("_") or name == "model_config" or name.isupper() or is_classvar:
                    continue
                if field.value is not None and _has_config_default(field.value):
                    self._hit("config_defaults", field)
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        if any(alias.name == "examples" or alias.name.startswith("examples.") for alias in node.names):
            self._hit("example_imports", node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module and (node.module == "examples" or node.module.startswith("examples.")):
            self._hit("example_imports", node)

    def visit_Assert(self, node: ast.Assert) -> None:
        self._hit("asserts", node)
        self.generic_visit(node)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        caught = node.type.elts if isinstance(node.type, ast.Tuple) else [node.type]
        if any(
            exception is None or _dotted(exception) in {"Exception", "BaseException"} for exception in caught
        ) and not _always_reraises(node):
            self._hit("broad_excepts", node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        callee = name.rpartition(".")[2]
        receiver = name.rpartition(".")[0].rpartition(".")[2]
        if callee == "load_dotenv" and self.dotenv_line is None:
            self.dotenv_line = node.lineno
        if (
            name in {"os.environ.get", "os.getenv"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            self.env_refs.append((node.args[0].value, self.path, node.lineno, self.lines[node.lineno - 1].strip()))
        if (name == "getattr" and len(node.args) == 3 and _dotted(node.args[0]) != "self") or (
            callee == "get" and node.args and _CONFIG_NAME.search(receiver)
        ):
            self._hit("fallbacks", node)
        if self.library and (name in _SIDE_EFFECT_CALLS or callee in _SIDE_EFFECT_ATTRIBUTES):
            self._hit("side_effects", node)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if (
            isinstance(node.ctx, ast.Load)
            and _dotted(node.value) == "os.environ"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            self.env_refs.append((node.slice.value, self.path, node.lineno, self.lines[node.lineno - 1].strip()))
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
        if self.library and any(
            (isinstance(t, ast.Subscript) and _dotted(t.value) in {"os.environ", "sys.argv"})
            or _dotted(t) == "sys.argv"
            for t in node.targets
        ):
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


def _always_reraises(handler: ast.ExceptHandler) -> bool:
    """Whether every control-flow path through an `except` handler unconditionally re-raises."""

    def exits_early(block: list[ast.stmt], *, in_loop: bool = False) -> bool:
        for stmt in block:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(stmt, ast.Return) or (not in_loop and isinstance(stmt, (ast.Break, ast.Continue))):
                return True
            if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                if exits_early(stmt.body, in_loop=True) or exits_early(stmt.orelse, in_loop=in_loop):
                    return True
                continue
            for _, value in ast.iter_fields(stmt):
                if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
                    if exits_early(value, in_loop=in_loop):
                        return True
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, ast.ExceptHandler) and exits_early(child.body, in_loop=in_loop):
                    return True
                if type(child).__name__ == "match_case" and exits_early(child.body, in_loop=in_loop):
                    return True
        return False

    def ends_with_reraise(block: list[ast.stmt]) -> bool:
        if not block:
            return False
        last = block[-1]
        if isinstance(last, ast.Raise):
            return last.exc is None or (
                handler.name is not None and isinstance(last.exc, ast.Name) and last.exc.id == handler.name
            )
        if isinstance(last, ast.If):
            return bool(last.orelse) and ends_with_reraise(last.body) and ends_with_reraise(last.orelse)
        if isinstance(last, (ast.With, ast.AsyncWith)):
            return ends_with_reraise(last.body)
        if isinstance(last, ast.Try) or type(last).__name__ == "TryStar":
            return ends_with_reraise(last.finalbody) or (
                ends_with_reraise(last.orelse if last.orelse else last.body)
                and all(ends_with_reraise(inner.body) for inner in last.handlers)
            )
        return False

    return bool(handler.body) and not exits_early(handler.body) and ends_with_reraise(handler.body)


def _has_main_guard(tree: ast.Module) -> bool:
    return any(
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and _dotted(node.test.left) == "__name__"
        and any(isinstance(value, ast.Constant) and value.value == "__main__" for value in node.test.comparators)
        for node in tree.body
    )


def _has_config_default(value: ast.expr) -> bool:
    """Whether a Hydra target field initializer supplies a default rather than pure `Field(...)` constraints."""
    if isinstance(value, ast.Call) and _dotted(value.func).rpartition(".")[2] in {"Field", "field"}:
        if value.args and not (isinstance(value.args[0], ast.Constant) and value.args[0].value is Ellipsis):
            return True
        return any(
            (kw.arg == "default" and not (isinstance(kw.value, ast.Constant) and kw.value.value is Ellipsis))
            or kw.arg == "default_factory"
            for kw in value.keywords
        )
    return True


def _example_import_hits(path: str, tree: ast.Module, lines: list[str]) -> list[_Hit]:
    hits = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Import)
            and any(alias.name == "examples" or alias.name.startswith("examples.") for alias in node.names)
        ) or (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
            and (node.module == "examples" or node.module.startswith("examples."))
        ):
            hits.append(_Hit("example_imports", path, node.lineno, lines[node.lineno - 1].strip()))
    return hits


def _env_drift_hits(
    declared: set[str],
    has_env_example: bool,
    yaml_refs: list[tuple[str, str, int, str]],
    py_refs: list[tuple[str, str, int, str]],
    dotenv_place: tuple[str, int] | None,
    *,
    has_env_file: bool = False,
) -> list[_Hit]:
    """Compare environment variables referenced in code/configs against `.env.example`."""
    hits: list[_Hit] = []
    if not has_env_example:
        if yaml_refs:
            _, path, line, _ = yaml_refs[0]
            hits.append(_Hit("env_drift", path, line, ".env.example is missing"))
        elif dotenv_place is not None:
            hits.append(_Hit("env_drift", dotenv_place[0], dotenv_place[1], ".env.example is missing"))
        elif has_env_file:
            hits.append(_Hit("env_drift", ".env", 1, ".env.example is missing"))
        return hits

    for name, path, line, _ in yaml_refs:
        if name not in declared:
            hits.append(_Hit("env_drift", path, line, f"{name} missing from .env.example"))
    for name, path, line, _ in py_refs:
        if name not in declared and name not in _SYSTEM_ENV_VARS and not name.startswith(_SYSTEM_ENV_PREFIXES):
            hits.append(_Hit("env_drift", path, line, f"{name} missing from .env.example"))
    return hits


# ------------------------------------------------------------------
# Records (outputs/ and docs/)
# ------------------------------------------------------------------


def _scan_records(repo: Path) -> list[_Hit]:
    """Check `outputs/` and `docs/` against the deterministic rules in `records.md`."""
    hits: list[_Hit] = []

    def check_links(md_path: Path, rel_path: str, lines: list[str], rule: str) -> None:
        in_fence = False
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for match in _MD_LINK.finditer(line):
                target = match[1].strip("<>").split("#", 1)[0].split("?", 1)[0]
                if not target or "://" in target or target.startswith(("mailto:", "#")):
                    continue
                if not ((md_path.parent / target).exists() or (repo / target).exists()):
                    hits.append(_Hit(rule, rel_path, number, f"Broken link: {target}"))

    outputs_dir = repo / "outputs"
    if outputs_dir.is_dir():
        pending = [outputs_dir]
        while pending:
            current = pending.pop()
            for child in sorted(current.iterdir()):
                if child.is_symlink() or not child.is_dir():
                    continue
                rel = child.relative_to(repo).as_posix()
                if _TIMESTAMP_DIR.match(child.name) or _SESSION_DIR.match(child.name):
                    hits.append(
                        _Hit(
                            "Name outputs by what they contain",
                            rel,
                            1,
                            f"Timestamp/session/turn directory name: {child.name}",
                        )
                    )
                else:
                    pending.append(child)

    work_memory_dir = repo / "docs" / "work-memory"
    if work_memory_dir.is_dir():
        for md_path in sorted(work_memory_dir.iterdir()):
            if not md_path.is_file():
                continue
            rel = md_path.relative_to(repo).as_posix()
            if md_path.name.lower() == "readme.md":
                hits.append(_Hit("Keep one work-memory file per week", rel, 1, "Work-memory README is not allowed"))
                continue
            if not md_path.name.endswith(".md"):
                continue
            rule = "Keep one work-memory file per week"
            match = _WEEKLY_FILE.match(md_path.name)
            if not match:
                hits.append(_Hit(rule, rel, 1, f"Filename must be YYYY-MM-DD.md (Monday): {md_path.name}"))
            else:
                try:
                    file_date = datetime.date.fromisoformat(match[1])
                except ValueError:
                    hits.append(_Hit(rule, rel, 1, f"Invalid calendar date in filename: {md_path.name}"))
                else:
                    if file_date.weekday() != 0:
                        weekday = file_date.strftime("%A")
                        hits.append(_Hit(rule, rel, 1, f"Weekly filename {match[1]} is {weekday}, not Monday"))

            lines = md_path.read_text(encoding="utf-8", errors="replace").splitlines()
            check_links(md_path, rel, lines, rule)
            entries: list[tuple[int, str, list[str]]] = []
            in_fence = False
            for number, line in enumerate(lines, 1):
                if line.lstrip().startswith("```"):
                    in_fence = not in_fence
                    continue
                if not in_fence and (header := _ENTRY_HEADER.match(line)):
                    entries.append((number, header[1], []))
                elif entries and not in_fence:
                    entries[-1][2].append(line)

            prev_date: datetime.date | None = None
            for line_no, date_text, body_lines in entries:
                try:
                    entry_date = datetime.date.fromisoformat(date_text)
                except ValueError:
                    hits.append(_Hit(rule, rel, line_no, f"Invalid entry date: {date_text}"))
                else:
                    if prev_date is not None and entry_date < prev_date:
                        hits.append(_Hit(rule, rel, line_no, f"Entry {date_text} is older than previous {prev_date}"))
                    prev_date = entry_date
                status_value: str | None = None
                for body_line in body_lines:
                    if status_match := _STATUS_FIELD.match(body_line.strip()):
                        status_value = status_match[1]
                        break
                if status_value is None:
                    hits.append(_Hit(rule, rel, line_no, "Missing Status field"))
                else:
                    status_text = status_value.lstrip(":： `*_\t")
                    label = re.match(r"([A-Za-z]+)", status_text)
                    if not label or label[1].lower() not in _STATUS_LABELS:
                        msg = f"Invalid or missing Status label: {status_value[:40]}"
                        hits.append(_Hit(rule, rel, line_no, msg))

    status_path = repo / "docs" / "status.md"
    if status_path.is_file():
        rule = "Keep docs/status.md current"
        rel = status_path.relative_to(repo).as_posix()
        lines = status_path.read_text(encoding="utf-8", errors="replace").splitlines()
        check_links(status_path, rel, lines, rule)
        in_fence = False
        sections: list[tuple[int, str, list[tuple[str, int]]]] = []
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            if line.startswith("## "):
                sections.append((number, line[3:].strip(), []))
            elif sections:
                for ref in _WORK_MEMORY_REF.finditer(line):
                    sections[-1][2].append((ref[1], number))
        index_section = next((section for section in sections if _WEEKLY_INDEX_HEADING.search(section[1])), None)
        if index_section is None and len(sections) >= 2:
            index_section = next((section for section in reversed(sections) if section[2]), sections[1])
        listed_weekly = index_section[2] if index_section is not None else []
        seen: set[str] = set()
        for name, line_no in listed_weekly:
            if name in seen:
                hits.append(_Hit(rule, rel, line_no, f"Weekly file listed more than once: {name}"))
            else:
                seen.add(name)
    return hits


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
    rows = [("lines", "Production lines", ""), ("largest", "Largest module", "")]
    rows += [(key, _label(key, line_length), rule) for key, (_, rule) in _SIGNALS.items()]
    if base is None:
        output = [f"  kmc scan   working tree · {now['files']} production files", ""]
        output += [f"  {label:<34}{now[key]:>8,}   {rule}" for key, label, rule in rows]
    else:
        output = [f"  kmc scan   {base_ref} → working tree · {base['files']} → {now['files']} production files", ""]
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


def _render_records(hits: list[_Hit]) -> str:
    output = [f"  kmc records   outputs/ and docs/ · {len(hits)} signals"]
    for rule in _RECORD_RULES:
        found = sorted((hit for hit in hits if hit.signal == rule), key=lambda hit: (hit.path, hit.line))
        if found:
            output += ["", f"  {rule} ({len(found)})"]
            output += [f"    {hit.path}:{hit.line}   {hit.text[:100]}" for hit in found]
    output += ["", "  Signals, not verdicts: confirm each one against records.md before acting on it."]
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
