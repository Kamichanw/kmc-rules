"""Scan a repository's production code for kmc-rules signals: print a scoreboard, or where each signal is.

Usage:
    cd my-research-repo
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
    "repeated_settings": ("Settings repeated across configs", "Experiment settings live in configs/"),
    "config_defaults": ("Config defaults in Python", "Experiment settings live in configs/"),
    "constant_fields": ("Single-value config fields", "Experiment settings live in configs/"),
    "env_drift": ("Env / .env.example drift", "Keep environment variables in .env"),
    "asserts": ("assert statements", "Don't guard against your own code"),
    "guards": ("Assert-like guards", "Don't guard against your own code"),
    "broad_excepts": ("Broad except", "Let failures surface"),
    "prints": ("print in library code", "Log what informs a decision"),
    "side_effects": ("Library side effects", "Keep process-wide state at the entry point"),
    "path_imports": ("Code loaded by path", "Keep process-wide state at the entry point"),
    "example_imports": ("Imports from examples/", "Group directories by role"),
    "local_imports": ("Local imports without a reason", "Import at module scope"),
    "unshared_public": ("Public API unused outside module", "Mark visibility by production use"),
    "single_use_helpers": ("Single-call private helpers", "Inline single-use code"),
    "undocumented": ("Public API without docstring", "Document the contract, not the implementation"),
    "no_args": ("Docstrings without Args", "Document the contract, not the implementation"),
    "no_usage": ("Entry points without Usage", "Start each entry point with its usage"),
    "unannotated": ("Public functions not fully typed", "Mark visibility by production use"),
    "long_lines": ("Long lines", "Style"),
}
_RECORD_RULES = (
    "Name outputs by what they contain",
    "Keep one work-memory file per week",
    "Keep docs/research-status.md current",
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
_TRIVIAL_NUMBERS = {0.0, 1.0, -1.0}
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
_NON_REGISTRATION_DECORATORS = {"dataclass", "staticmethod", "classmethod", "final", "lru_cache", "cache", "property"}
_BOUNDARY_EXCEPTIONS = {
    "FileNotFoundError",
    "OSError",
    "IOError",
    "PermissionError",
    "ImportError",
    "ModuleNotFoundError",
    "NotImplementedError",
    "KeyError",
    "LookupError",
    "TimeoutError",
    "ConnectionError",
}
_IO_GUARD_ATTRS = {"exists", "is_file", "is_dir", "is_symlink", "which"}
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
_MAX_INLINE_HELPER_LINES = 8
_TIMESTAMP_DIR = re.compile(
    r"(?:^|[-_])(?:20\d{2}[-_]?(?:0[1-9]|1[0-2])[-_]?(?:0[1-9]|[12]\d|3[01])|\d{6,8}[_-]\d{6})(?:$|[-_])"
)
_SESSION_DIR = re.compile(r"^(?:session|turn)[-_]?\d*$", re.IGNORECASE)
_WEEKLY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_ENTRY_HEADER = re.compile(r"^###\s+(\d{4}-\d{2}-\d{2})\b")
_MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)")
_WORK_MEMORY_REF = re.compile(r"work-memory/(\d{4}-\d{2}-\d{2}\.md)")
_STATUS_LABELS = {"settled", "provisional", "rejected", "retracted", "superseded"}
_TEMPLATE_FIELDS = (
    ("Status", re.compile(r"^\*\*(?:Status|状态)\b[^*]*\*\*\s*(.*)")),
    ("Question", re.compile(r"^\*\*(?:Question|问题|变更)\b[^*]*\*\*")),
    ("Lesson", re.compile(r"^\*\*(?:Lesson|教训|经验|启示)\b[^*]*\*\*")),
    ("Verification", re.compile(r"^\*\*(?:Verification|验证)\b[^*]*\*\*")),
    ("Artifacts", re.compile(r"^\*\*(?:Artifacts|产物|附件)\b[^*]*\*\*")),
)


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
    now, hits = _scan(now_sources, line_length, test_sources=now_tests)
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
            base, _ = _scan(base_sources, line_length, test_sources=base_tests)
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
    """Keep production Python, shell entry points, YAML, and root env/project files; skip tests and vendored code."""
    parts = PurePosixPath(path).parts
    if not parts:
        return False
    name = parts[-1]
    if len(parts) == 1 and name in {".env", ".env.example", "pyproject.toml"}:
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
) -> tuple[Counter[str], list[_Hit]]:
    """Find every signal in the given files.

    Args:
        sources: File contents keyed by repository-relative path.
        line_length: Longest line that doesn't count as long.
        test_sources: Optional Python test file contents checked only for disallowed `examples/` imports.

    Returns:
        The counts per signal, plus `files` (Python files scanned), `lines` (code lines), `largest` (code lines in
        the largest module), `raises` (raise statements), and `unparsed` (Python files that failed to parse); and the
        hits. For copied code and repeated settings, the count is the number of extra copies and the hits are every
        copy.
    """
    counts = Counter()
    hits = []
    settings = defaultdict(list)
    yaml_defaults: dict[str, dict[tuple[str, object], list[tuple[str, int]]]] = defaultdict(lambda: defaultdict(list))
    yaml_env_refs: list[tuple[str, str, int, str]] = []
    target_names: set[str] = set()
    declared_env: dict[str, int] = {}
    has_env_example = False
    pyproject_text = ""
    trees = {}
    for path, source in sources.items():
        if path == ".env":
            hits.append(_Hit("env_drift", ".env", 1, ".env is tracked or not git-ignored"))
            continue
        if path == ".env.example":
            has_env_example = True
            for number, line in enumerate(source.splitlines(), 1):
                stripped = line.strip()
                if match := (_ENV_EXAMPLE_VAR.match(stripped) or _ENV_EXAMPLE_COMMENT_VAR.match(stripped)):
                    declared_env.setdefault(match[1], number)
            continue
        if path == "pyproject.toml":
            pyproject_text = source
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
                if key == "_target_":
                    target_names.add(value.strip().strip("'\"").rpartition(".")[2])
                if in_config_dir and _is_distinctive(key, value):
                    settings[f"{key}: {value}"].append((path, number))
                if (
                    in_config_dir
                    and key != "_target_"
                    and value not in _TRIVIAL_SETTINGS
                    and not value.startswith("${")
                    and (norm := _normalize_yaml_value(value)) is not None
                ):
                    yaml_defaults[key.rpartition(".")[2]][norm].append((path, number))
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
    py_env_refs: list[tuple[str, str, int, str]] = []
    dotenv_place: tuple[str, int] | None = None
    for path, tree in trees.items():
        lines = sources[path].splitlines()
        counts["raises"] += sum(isinstance(node, ast.Raise) for node in ast.walk(tree))
        functions += _functions(path, tree, lines)
        library = not (path.startswith("scripts/") or _has_main_guard(tree))
        visitor = _SignalVisitor(
            path,
            lines,
            library=library,
            guard_helpers=guard_helpers,
            yaml_defaults=yaml_defaults,
        )
        visitor.visit(tree)
        hits += visitor.hits
        py_env_refs += visitor.env_refs
        if dotenv_place is None and visitor.dotenv_line is not None:
            dotenv_place = (path, visitor.dotenv_line)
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

    for path, source in (test_sources or {}).items():
        try:
            test_tree = ast.parse(source)
        except SyntaxError:
            continue
        hits += _example_import_hits(path, test_tree, source.splitlines())

    hits += _env_drift_hits(declared_env, has_env_example, yaml_env_refs, py_env_refs, dotenv_place, sources)
    hits += _visibility_and_inline_hits(trees, sources, target_names, pyproject_text)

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

    def __init__(
        self,
        path: str,
        lines: list[str],
        *,
        library: bool,
        guard_helpers: set[str],
        yaml_defaults: dict[str, dict[tuple[str, object], list[tuple[str, int]]]],
    ) -> None:
        self.path = path
        self.lines = lines
        self.library = library
        self.guard_helpers = guard_helpers
        self.yaml_defaults = yaml_defaults
        self.depth = 0  # functions enclosing the current node
        self.in_guard_helper = False
        self.dotenv_line: int | None = None
        self.env_refs: list[tuple[str, str, int, str]] = []
        self.hits: list[_Hit] = []

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._check_default_args(node)
        was_guard = self.in_guard_helper
        self.in_guard_helper = was_guard or (self.depth == 0 and node.name in self.guard_helpers)
        self.depth += 1
        self.generic_visit(node)
        self.depth -= 1
        self.in_guard_helper = was_guard

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node.name.endswith("Config"):
            for field in node.body:
                if not (isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)):
                    continue
                name = field.target.id
                base = field.annotation.value if isinstance(field.annotation, ast.Subscript) else field.annotation
                is_classvar = _dotted(base).rpartition(".")[2] == "ClassVar"
                if name.startswith("_") or name == "model_config" or name.isupper() or is_classvar:
                    continue
                text = self.lines[field.lineno - 1].strip()
                if _single_value(field.annotation):
                    self.hits.append(_Hit("constant_fields", self.path, field.lineno, text))
                elif field.value is not None and _has_config_default(field.value):
                    self.hits.append(_Hit("config_defaults", self.path, field.lineno, text))
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        if self.library and self.depth and not self._has_comment(node.lineno):
            self._hit("local_imports", node)
        if any(alias.name == "examples" or alias.name.startswith("examples.") for alias in node.names):
            self._hit("example_imports", node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if self.library and self.depth and not self._has_comment(node.lineno):
            self._hit("local_imports", node)
        if node.level == 0 and node.module and (node.module == "examples" or node.module.startswith("examples.")):
            self._hit("example_imports", node)

    def visit_If(self, node: ast.If) -> None:
        if not self.in_guard_helper and _is_inline_guard(node):
            self._hit("guards", node)
        self.generic_visit(node)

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
        if callee == "load_dotenv" and self.dotenv_line is None:
            self.dotenv_line = node.lineno
        if name in {"os.environ.get", "os.getenv"} and node.args:
            if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                self.env_refs.append((node.args[0].value, self.path, node.lineno, self.lines[node.lineno - 1].strip()))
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
        targets = node.targets
        if self.library and any(isinstance(t, ast.Subscript) and _dotted(t.value) == "os.environ" for t in targets):
            self._hit("side_effects", node)
        self.generic_visit(node)

    def _check_default_args(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if not self.yaml_defaults:
            return
        positional = [*node.args.posonlyargs, *node.args.args]
        pairs = list(zip(positional[len(positional) - len(node.args.defaults) :], node.args.defaults))
        pairs += [
            (arg, default)
            for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults)
            if default is not None
        ]
        for arg, default in pairs:
            values = self.yaml_defaults.get(arg.arg)
            if not values:
                continue
            norm = _normalize_ast_value(default)
            if norm is not None and norm in values:
                places = ", ".join(f"{path}:{line}" for path, line in values[norm])
                hit_text = f"{arg.arg}={ast.unparse(default)}   ≈ {places}"
                self.hits.append(_Hit("config_defaults", self.path, default.lineno, hit_text))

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


def _has_config_default(value: ast.expr) -> bool:
    """Whether a `*Config` field initializer supplies a default rather than pure `Field(...)` constraints."""
    if isinstance(value, ast.Call) and _dotted(value.func).rpartition(".")[2] in {"Field", "field"}:
        if value.args and not (isinstance(value.args[0], ast.Constant) and value.args[0].value is Ellipsis):
            return True
        return any(
            (kw.arg == "default" and not (isinstance(kw.value, ast.Constant) and kw.value.value is Ellipsis))
            or kw.arg == "default_factory"
            for kw in value.keywords
        )
    return True


def _is_inline_guard(node: ast.If) -> bool:
    """Whether a single-branch `if ...: raise` resembles an internal `assert` rewritten as a raise."""
    if node.orelse or len(node.body) != 1 or not isinstance(node.body[0], ast.Raise):
        return False
    exc = node.body[0].exc
    exc_name = _dotted(exc.func if isinstance(exc, ast.Call) else exc).rpartition(".")[2] if exc is not None else ""
    if exc_name == "AssertionError":
        return True
    if exc_name in _BOUNDARY_EXCEPTIONS:
        return False
    test = node.test
    if any(isinstance(child, ast.Call) and _dotted(child.func) == "isinstance" for child in ast.walk(test)):
        return True
    if (
        isinstance(test, ast.Compare)
        and any(isinstance(op, (ast.Is, ast.IsNot)) for op in test.ops)
        and any(isinstance(comp, ast.Constant) and comp.value is None for comp in test.comparators)
    ):
        return True
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        io_check = any(
            isinstance(child, ast.Call)
            and (
                _dotted(child.func).rpartition(".")[2] in _IO_GUARD_ATTRS
                or _dotted(child.func).startswith("os.path.")
            )
            for child in ast.walk(test.operand)
        )
        return not io_check
    return False


def _normalize_yaml_value(raw: str) -> tuple[str, object] | None:
    stripped = raw.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {"'", '"'}:
        text = stripped[1:-1]
        return ("str", text) if len(text) >= _MIN_SETTING_CHARS else None
    try:
        number = float(stripped)
    except ValueError:
        return ("str", stripped) if len(stripped) >= _MIN_SETTING_CHARS else None
    return None if number in _TRIVIAL_NUMBERS else ("num", number)


def _normalize_ast_value(node: ast.expr) -> tuple[str, object] | None:
    value: object
    if isinstance(node, ast.Constant):
        value = node.value
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and isinstance(node.operand, ast.Constant):
        if isinstance(node.operand.value, (int, float)) and not isinstance(node.operand.value, bool):
            value = -node.operand.value
        else:
            return None
    else:
        return None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return None if number in _TRIVIAL_NUMBERS else ("num", number)
    if isinstance(value, str):
        return ("str", value) if len(value) >= _MIN_SETTING_CHARS else None
    return None


def _example_import_hits(path: str, tree: ast.Module, lines: list[str]) -> list[_Hit]:
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            alias.name == "examples" or alias.name.startswith("examples.") for alias in node.names
        ):
            hits.append(_Hit("example_imports", path, node.lineno, lines[node.lineno - 1].strip()))
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module
            and (node.module == "examples" or node.module.startswith("examples."))
        ):
            hits.append(_Hit("example_imports", path, node.lineno, lines[node.lineno - 1].strip()))
    return hits


def _env_drift_hits(
    declared: dict[str, int],
    has_env_example: bool,
    yaml_refs: list[tuple[str, str, int, str]],
    py_refs: list[tuple[str, str, int, str]],
    dotenv_place: tuple[str, int] | None,
    sources: dict[str, str],
) -> list[_Hit]:
    """Compare environment variables referenced in code/configs against `.env.example`."""
    hits: list[_Hit] = []
    if not has_env_example:
        if yaml_refs:
            _, path, line, _ = yaml_refs[0]
            hits.append(_Hit("env_drift", path, line, ".env.example is missing"))
        elif dotenv_place is not None:
            hits.append(_Hit("env_drift", dotenv_place[0], dotenv_place[1], ".env.example is missing"))
        return hits

    referenced: set[str] = set()
    for name, path, line, _ in yaml_refs:
        referenced.add(name)
        if name not in declared:
            hits.append(_Hit("env_drift", path, line, f"{name} missing from .env.example"))
    for name, path, line, _ in py_refs:
        referenced.add(name)
        if name not in declared and name not in _SYSTEM_ENV_VARS and not name.startswith(_SYSTEM_ENV_PREFIXES):
            hits.append(_Hit("env_drift", path, line, f"{name} missing from .env.example"))
    non_env_corpus = "\n".join(text for path, text in sources.items() if path not in {".env", ".env.example"})
    for name, line in declared.items():
        if name not in referenced and not re.search(rf"\b{re.escape(name)}\b", non_env_corpus):
            hits.append(_Hit("env_drift", ".env.example", line, f"{name} is unused in production code/configs"))
    return hits


def _visibility_and_inline_hits(
    trees: dict[str, ast.Module],
    sources: dict[str, str],
    target_names: set[str],
    pyproject_text: str,
) -> list[_Hit]:
    """Flag library public symbols never referenced in another file, and short single-call module helpers."""
    ref_files: dict[str, set[str]] = defaultdict(set)
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                ref_files[node.id].add(path)
            elif isinstance(node, ast.Attribute):
                ref_files[node.attr].add(path)
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    ref_files[alias.name].add(path)
    for name in target_names:
        ref_files[name].add("<yaml>")
    for match in re.finditer(r":([A-Za-z_][A-Za-z0-9_]*)", pyproject_text):
        ref_files[match[1]].add("<pyproject>")

    hits: list[_Hit] = []
    for path, tree in trees.items():
        lines = sources[path].splitlines()
        library = not (path.startswith("scripts/") or _has_main_guard(tree))
        is_package_entry = PurePosixPath(path).name in {"__init__.py", "__main__.py"}
        exported: set[str] = set()
        for stmt in tree.body:
            if (
                isinstance(stmt, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "__all__" for t in stmt.targets)
                and isinstance(stmt.value, (ast.List, ast.Tuple, ast.Set))
            ):
                exported.update(
                    elt.value
                    for elt in stmt.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                )

        if library and not is_package_entry:
            for node in tree.body:
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if node.name.startswith("_") or node.name == "main" or node.name in exported or _is_overload(node):
                    continue
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_cli_callback(node):
                    continue
                if any(
                    _dotted(dec.func if isinstance(dec, ast.Call) else dec).rpartition(".")[2]
                    not in _NON_REGISTRATION_DECORATORS
                    for dec in node.decorator_list
                ):
                    continue
                if not (ref_files[node.name] - {path}):
                    hits.append(_Hit("unshared_public", path, node.lineno, lines[node.lineno - 1].strip()))

        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not node.name.startswith("_") or node.name.startswith("__") or node.decorator_list:
                continue
            if ref_files[node.name] - {path}:
                continue
            body = node.body[1:] if ast.get_docstring(node) is not None else node.body
            if not body:
                continue
            start_line = body[0].lineno
            end_line = body[-1].end_lineno or body[-1].lineno
            code_lines = sum(
                1 for text in lines[start_line - 1 : end_line] if text.strip() and not text.lstrip().startswith("#")
            )
            if code_lines > _MAX_INLINE_HELPER_LINES:
                continue
            if any(isinstance(child, (ast.Yield, ast.YieldFrom)) for child in ast.walk(node)):
                continue
            if any(
                isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load) and child.id == node.name
                for stmt in body
                for child in ast.walk(stmt)
            ):
                continue
            total_refs = 0
            call_refs = 0
            for other in tree.body:
                if other is node:
                    continue
                for child in ast.walk(other):
                    if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load) and child.id == node.name:
                        total_refs += 1
                    elif (
                        isinstance(child, ast.Call)
                        and isinstance(child.func, ast.Name)
                        and child.func.id == node.name
                    ):
                        call_refs += 1
            if total_refs == 1 and call_refs == 1:
                hits.append(_Hit("single_use_helpers", path, node.lineno, lines[node.lineno - 1].strip()))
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
                if _TIMESTAMP_DIR.search(child.name) or _SESSION_DIR.match(child.name):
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

    weekly_files: list[str] = []
    work_memory_dir = repo / "docs" / "work-memory"
    if work_memory_dir.is_dir():
        for md_path in sorted(work_memory_dir.iterdir()):
            if not md_path.is_file():
                continue
            rel = md_path.relative_to(repo).as_posix()
            if md_path.name.lower() == "readme.md":
                hits.append(_Hit("Keep docs/research-status.md current", rel, 1, "Work-memory README is not allowed"))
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
                    weekly_files.append(md_path.name)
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
                found_fields: dict[str, str] = {}
                for body_line in body_lines:
                    stripped = body_line.strip()
                    for field_name, pattern in _TEMPLATE_FIELDS:
                        if field_name not in found_fields and (field_match := pattern.match(stripped)):
                            found_fields[field_name] = field_match[1] if field_match.lastindex else ""
                missing = [field_name for field_name, _ in _TEMPLATE_FIELDS if field_name not in found_fields]
                if missing:
                    hits.append(_Hit(rule, rel, line_no, f"Missing template field(s): {', '.join(missing)}"))
                if "Status" in found_fields:
                    status_text = found_fields["Status"].lstrip(":： `*_\t")
                    label = re.match(r"([A-Za-z]+)", status_text)
                    if not label or label[1].lower() not in _STATUS_LABELS:
                        msg = f"Invalid or missing Status label: {found_fields['Status'][:40]}"
                        hits.append(_Hit(rule, rel, line_no, msg))

    status_path = repo / "docs" / "research-status.md"
    if status_path.is_file():
        rule = "Keep docs/research-status.md current"
        rel = status_path.relative_to(repo).as_posix()
        lines = status_path.read_text(encoding="utf-8", errors="replace").splitlines()
        check_links(status_path, rel, lines, rule)
        in_fence = False
        h2_lines: list[int] = []
        listed_weekly: list[tuple[str, int]] = []
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            if line.startswith("## "):
                h2_lines.append(number)
            for ref in _WORK_MEMORY_REF.finditer(line):
                listed_weekly.append((ref[1], number))
        if len(h2_lines) != 2:
            line_no = h2_lines[0] if h2_lines else 1
            hits.append(_Hit(rule, rel, line_no, f"Expected 2 `##` sections, found {len(h2_lines)}"))
        seen: set[str] = set()
        ordered: list[tuple[str, int]] = []
        for name, line_no in listed_weekly:
            if name in seen:
                hits.append(_Hit(rule, rel, line_no, f"Weekly file listed more than once: {name}"))
            else:
                seen.add(name)
                ordered.append((name, line_no))
        for index in range(1, len(ordered)):
            if ordered[index][0] < ordered[index - 1][0]:
                msg = f"Weekly index not oldest-first: {ordered[index][0]} after {ordered[index - 1][0]}"
                hits.append(_Hit(rule, rel, ordered[index][1], msg))
        for name in weekly_files:
            if name not in seen:
                hits.append(_Hit(rule, rel, 1, f"Weekly file missing from index: docs/work-memory/{name}"))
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
