"""The web app imports nothing the serving machine has not got.

requirements.txt is one file holding two different things: what the site
needs in order to serve a page, and what the ETL and the tests need in
order to build the corpus. The comment inside it says so. What nothing
said is that the SERVER only has the first set.

Found by comparing the two trees before a deploy: the staged
requirements.txt pins `numpy==2.5.2` and the live venv has no numpy at
all. `etl/network.py` imports it, so had any serving module reached that
far the deploy would have taken a page down, and not at boot either, but
the first time a reader opened whichever page touched it.

It did not, and that was luck rather than design: the ten mentions of
`etl.network` under web/ are all in comments and docstrings. This turns
the luck into a rule.

READ STATICALLY, on purpose. The first version installed a sys.meta_path
hook to make numpy look absent and then imported every module. It passed
with `import numpy` added to web/spine.py, because Python 3.12 dropped
find_module/load_module from meta-path finders and the hook was never
consulted. An import hook also loses to whatever is already in
sys.modules. Parsing the source answers the question without depending on
either.

The walk is transitive: a serving module that imports an etl module
inherits whatever that one imports, which is exactly the shape the numpy
problem would have had.
"""
from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Pinned for building the corpus and running the suite, not for serving.
# The live venv at /srv/rolls/.venv has none of these, checked against the
# server on 14 September 2026.
ETL_ONLY = frozenset({"numpy", "shapefile", "pyshp", "pytest", "httpx",
                      "_pytest"})

# Where a request starts. Everything these reach, reaches the reader.
ENTRY_POINTS = ("web.app",)


def _module_path(dotted: str) -> Path | None:
    p = REPO / Path(*dotted.split("."))
    if (p / "__init__.py").is_file():
        return p / "__init__.py"
    f = p.with_suffix(".py")
    return f if f.is_file() else None


def _imports(path: Path) -> set[str]:
    """Every module name this file imports, as written."""
    out: set[str] = set()
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:                      # relative: resolve upwards
                parts = path.relative_to(REPO).with_suffix("").parts
                base = list(parts[:-1] if parts[-1] != "__init__"
                            else parts[:-1])
                for _ in range(node.level - 1):
                    base = base[:-1]
                head = ".".join(base + ([node.module] if node.module else []))
            else:
                head = node.module or ""
            if not head:
                continue
            out.add(head)
            # `from .routes import dimensions` imports a MODULE under a name
            # that looks like an attribute. Missing these is how the first
            # draft walked web.app and never reached a single router; the
            # completeness test below caught it.
            for a in node.names:
                if a.name != "*":
                    out.add(f"{head}.{a.name}")
    return out


def _reachable() -> dict[str, set[str]]:
    """Every project module a request can reach, and what each imports."""
    seen: dict[str, set[str]] = {}
    queue = list(ENTRY_POINTS)
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        path = _module_path(name)
        if path is None:
            continue
        imports = _imports(path)
        seen[name] = imports
        for imp in imports:
            head = imp.split(".")[0]
            if head in ("web", "etl", "scripts") and _module_path(imp):
                queue.append(imp)
    return seen


def test_no_serving_module_needs_an_etl_only_package():
    graph = _reachable()
    assert len(graph) > 25, (
        f"only {len(graph)} modules reachable from web.app; the walk is"
        " broken and this test is not checking the site")
    offenders = []
    for name, imports in sorted(graph.items()):
        for imp in sorted(imports):
            if imp.split(".")[0] in ETL_ONLY:
                offenders.append(f"{name} imports {imp}")
    assert not offenders, (
        "reachable from web.app but not installed on the server, so the"
        " page 500s after a deploy:\n  " + "\n  ".join(offenders))


def test_the_walk_reaches_the_routers():
    """If the walk missed the route modules it would pass over anything
    they import, which is most of the site."""
    graph = _reachable()
    for must in ("web.routes.dimensions", "web.routes.search",
                 "web.routes.person", "web.searchlib", "web.db",
                 "web.context"):
        assert must in graph, f"the walk never reached {must}"


def test_requirements_still_says_which_is_which():
    """The file mixes serving and building pins, which is the condition
    that made this possible. It is allowed to, but it has to say so, and
    every ETL_ONLY name above has to actually be in there."""
    req = (REPO / "requirements.txt").read_text()
    assert "test-only" in req or "ETL" in req, (
        "requirements.txt no longer marks which pins are not needed to"
        " serve a page")
    named = {line.split("==")[0].split(">=")[0].strip().lower()
             for line in req.splitlines()
             if line.strip() and not line.startswith("#")}
    stale = [p for p in ETL_ONLY
             if p not in named and p not in ("shapefile", "_pytest")]
    assert not stale, (
        f"ETL_ONLY names packages requirements.txt no longer pins: {stale}."
        " Either the pin moved or this list is out of date")
