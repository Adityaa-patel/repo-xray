"""Walk a directory, parse imports/symbols and attach git churn.

Python gets a real AST. The other languages use small regexes, which is enough
to resolve the imports we care about (relative paths and include statements).
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "venv", ".venv", "env",
    "dist", "build", "__pycache__", "target", "out", ".next", ".nuxt",
    "coverage", ".idea", ".vscode", ".pytest_cache", ".mypy_cache",
    "site-packages", "vendor",
}

LANGUAGE_BY_EXT = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".hh": "cpp",
    ".java": "java",
}

JS_EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"]
MAX_SOURCE_BYTES = 60_000
MAX_SOURCE_LINES = 400


@dataclass
class FileInfo:
    id: str
    language: str
    loc: int
    size: int
    symbols: list[dict] = field(default_factory=list)
    source: str = ""
    truncated: bool = False
    imports: list[str] = field(default_factory=list)
    churn: int = 0
    last_commit: float | None = None


def iter_source_files(root: Path):
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORED_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            suffix = Path(name).suffix.lower()
            if suffix in LANGUAGE_BY_EXT:
                yield Path(current) / name


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1", errors="replace")


# ---------------------------------------------------------------------------
# python
# ---------------------------------------------------------------------------


def python_module_name(relative: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def python_symbols(tree: ast.AST) -> list[dict]:
    symbols: list[dict] = []

    def visit(body, prefix=""):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                symbols.append({"name": prefix + node.name, "kind": kind, "line": node.lineno})
            elif isinstance(node, ast.ClassDef):
                symbols.append({"name": prefix + node.name, "kind": "class", "line": node.lineno})
                visit(node.body, prefix=f"{node.name}.")
            elif isinstance(node, (ast.If, ast.Try)):
                # names inside try/except and if TYPE_CHECKING blocks still count
                visit(node.body, prefix)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body, prefix)

    visit(tree.body)
    return symbols


def python_import_names(tree: ast.AST) -> list[tuple[int, str, list[str]]]:
    """(level, module, names) for every import statement."""
    found: list[tuple[int, str, list[str]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((0, alias.name, []))
        elif isinstance(node, ast.ImportFrom):
            found.append((node.level or 0, node.module or "", [a.name for a in node.names]))
    return found


def resolve_python_import(
    relative: Path,
    level: int,
    module: str,
    names: list[str],
    module_map: dict[str, str],
) -> list[str]:
    current = python_module_name(relative)
    package = current.split(".")[:-1]

    if level:
        # one dot = current package, two dots = parent package, ...
        strip = level - 1
        base = package[: len(package) - strip] if strip else package
        if strip > len(package):
            base = []
    else:
        base = []

    parts = base + [p for p in module.split(".") if p]
    candidates = [".".join(parts)] if parts else []
    for name in names:
        if name != "*":
            candidates.append(".".join(parts + [name]))

    hits: list[str] = []
    for candidate in candidates:
        target = module_map.get(candidate)
        if target:
            hits.append(target)
            continue
        # `from pkg import submodule` where pkg/submodule.py exists
        prefix = candidate + "."
        for key, value in module_map.items():
            if key.startswith(prefix) and key.count(".") == candidate.count(".") + 1:
                hits.append(value)
    return hits


# ---------------------------------------------------------------------------
# other languages
# ---------------------------------------------------------------------------

JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[^'"]*?\s+from\s+)?|export\s+[^'"]*?\s+from\s+)['"]([^'"]+)['"]"""
    r"""|require\(\s*['"]([^'"]+)['"]\s*\)"""
    r"""|import\(\s*['"]([^'"]+)['"]\s*\)"""
)
JS_CLASS_RE = re.compile(r"\bclass\s+([A-Za-z_$][\w$]*)")
JS_FUNCTION_RE = re.compile(r"\b(?:async\s+)?function\s+([A-Za-z_$][\w$]*)")
JS_ARROW_RE = re.compile(r"\b(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(")
JS_EXPORT_DEFAULT_RE = re.compile(r"\bexport\s+default\s+(?:class|function)?\s*([A-Za-z_$][\w$]*)")

C_INCLUDE_RE = re.compile(r"""^\s*#\s*include\s+"([^"]+)\"""", re.MULTILINE)
C_FUNCTION_RE = re.compile(
    r"^[A-Za-z_][\w\s\*&:<>,]*?\b([A-Za-z_]\w*)\s*\([^;{)]*\)\s*\{",
    re.MULTILINE,
)

JAVA_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;", re.MULTILINE)
JAVA_CLASS_RE = re.compile(r"\b(?:class|interface|enum|record)\s+([A-Za-z_]\w*)")
JAVA_METHOD_RE = re.compile(
    r"^\s*(?:public|protected|private|static|final|synchronized|native|abstract|\s)+"
    r"[\w<>\[\],.\s]+\s+([A-Za-z_]\w*)\s*\(",
    re.MULTILINE,
)


def regex_symbols(pattern: re.Pattern, source: str, kind: str) -> list[dict]:
    seen = set()
    symbols = []
    for match in pattern.finditer(source):
        name = match.group(1)
        if name in seen or name in {"if", "for", "while", "switch", "catch", "return"}:
            continue
        seen.add(name)
        line = source.count("\n", 0, match.start()) + 1
        symbols.append({"name": name, "kind": kind, "line": line})
    return symbols


def js_symbols(source: str) -> list[dict]:
    symbols = regex_symbols(JS_CLASS_RE, source, "class")
    symbols += regex_symbols(JS_FUNCTION_RE, source, "function")
    symbols += regex_symbols(JS_ARROW_RE, source, "const")
    return symbols


def resolve_relative_import(base: Path, spec: str, root: Path, known: dict[str, FileInfo]):
    if not spec.startswith("."):
        return None
    target = (base / spec)
    candidates: list[Path] = []
    if target.suffix:
        candidates.append(target)
    for ext in JS_EXTENSIONS:
        candidates.append(Path(str(target) + ext))
    for ext in JS_EXTENSIONS:
        candidates.append(target / f"index{ext}")
    return _first_known(candidates, root, known)


def _first_known(candidates: list[Path], root: Path, known: dict[str, FileInfo]) -> str | None:
    root_resolved = root.resolve()
    for candidate in candidates:
        try:
            relative = candidate.resolve().relative_to(root_resolved).as_posix()
        except (ValueError, OSError):
            continue
        if relative in known:
            return relative
    return None


# ---------------------------------------------------------------------------
# git churn
# ---------------------------------------------------------------------------


def git_churn(root: Path) -> dict[str, tuple[int, float]]:
    if not (root / ".git").exists():
        return {}
    try:
        output = subprocess.run(
            ["git", "-C", str(root), "log", "--pretty=format:%ct", "--name-only", "--no-renames"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}

    counts: dict[str, int] = {}
    last: dict[str, float] = {}
    current_time = 0.0
    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.isdigit():
            current_time = float(line)
            continue
        counts[line] = counts.get(line, 0) + 1
        last[line] = max(last.get(line, 0.0), current_time)

    return {path: (counts[path], last.get(path, 0.0)) for path in counts}


# ---------------------------------------------------------------------------
# main entry
# ---------------------------------------------------------------------------


def scan(root: Path) -> dict:
    root = root.resolve()
    files: dict[str, FileInfo] = {}
    python_trees: dict[str, ast.AST] = {}

    for path in iter_source_files(root):
        try:
            relative = path.relative_to(root).as_posix()
        except ValueError:
            continue
        language = LANGUAGE_BY_EXT[path.suffix.lower()]
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > 2_000_000:  # skip generated monsters
            continue

        text = read_text(path)
        info = FileInfo(
            id=relative,
            language=language,
            loc=text.count("\n") + (1 if text and not text.endswith("\n") else 0),
            size=size,
        )

        if language == "python":
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError):
                tree = None
            if tree is not None:
                python_trees[relative] = tree
                info.symbols = python_symbols(tree)
        elif language in ("javascript", "typescript"):
            info.symbols = js_symbols(text)
        elif language in ("c", "cpp"):
            info.symbols = regex_symbols(C_FUNCTION_RE, text, "function")
        elif language == "java":
            info.symbols = regex_symbols(JAVA_CLASS_RE, text, "class")
            info.symbols += regex_symbols(JAVA_METHOD_RE, text, "method")

        preview = text
        truncated = False
        if len(preview) > MAX_SOURCE_BYTES:
            preview = preview[:MAX_SOURCE_BYTES]
            truncated = True
        lines = preview.splitlines()
        if len(lines) > MAX_SOURCE_LINES:
            preview = "\n".join(lines[:MAX_SOURCE_LINES])
            truncated = True
        info.source = preview
        info.truncated = truncated
        files[relative] = info

    # module map for python resolution
    module_map: dict[str, str] = {}
    for file_id in files:
        if files[file_id].language == "python":
            module_map[python_module_name(Path(file_id))] = file_id

    edges: dict[tuple[str, str], set[str]] = {}

    def add_edge(source: str, target: str, kind: str) -> None:
        if source == target:
            return
        edges.setdefault((source, target), set()).add(kind)

    for file_id, info in files.items():
        path = root / file_id
        if info.language == "python":
            tree = python_trees.get(file_id)
            if tree is None:
                continue
            for level, module, names in python_import_names(tree):
                for target in resolve_python_import(Path(file_id), level, module, names, module_map):
                    add_edge(file_id, target, "import")
        elif info.language in ("javascript", "typescript"):
            for match in JS_IMPORT_RE.finditer(info.source):
                spec = match.group(1) or match.group(2) or match.group(3)
                if not spec:
                    continue
                target = resolve_relative_import(path.parent, spec, root, files)
                if target:
                    add_edge(file_id, target, "import")
        elif info.language in ("c", "cpp"):
            for match in C_INCLUDE_RE.finditer(info.source):
                spec = match.group(1)
                candidates = [path.parent / spec, root / spec, root / "include" / spec]
                target = _first_known(candidates, root, files)
                if target:
                    add_edge(file_id, target, "include")
        elif info.language == "java":
            for match in JAVA_IMPORT_RE.finditer(info.source):
                spec = match.group(1).replace(".", "/") + ".java"
                candidates = [
                    root / spec,
                    root / "src" / "main" / "java" / spec,
                ]
                target = _first_known(candidates, root, files)
                if target:
                    add_edge(file_id, target, "import")

    churn = git_churn(root)
    for file_id, info in files.items():
        count, last = churn.get(file_id, (0, 0.0))
        info.churn = count
        info.last_commit = last or None

    return {
        "root": root.name or str(root),
        "root_path": str(root),
        "files": [
            {
                "id": info.id,
                "language": info.language,
                "loc": info.loc,
                "size": info.size,
                "symbols": info.symbols[:120],
                "source": info.source,
                "truncated": info.truncated,
                "churn": info.churn,
                "last_commit": info.last_commit,
            }
            for info in files.values()
        ],
        "edges": [
            {"source": source, "target": target, "kinds": sorted(kinds)}
            for (source, target), kinds in edges.items()
        ],
    }
