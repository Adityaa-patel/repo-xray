# repo-xray

Point it at a repository and it writes one HTML file you can open offline. The
report draws the file dependency graph, finds circular imports, and lets you see
what a file would take down with it if it changed.

No server, no database, no CDN. The graph data and the source previews are
inlined into the report, so it keeps working when you copy it somewhere else.

```mermaid
flowchart LR
    repo[(repository)] --> scan["scan.py<br/>walk · parse · resolve imports"]
    scan --> graph["graph.py<br/>Tarjan SCCs · fan-in/out · churn"]
    graph --> render["report.py + viewer.html<br/>inline json into the template"]
    render --> html[[xray-report.html]]
    graph -.-> csv[[--csv metrics]]
    graph -.-> json[[--json graph]]
```

## Use

```bash
# from the repo root
python -m xray .

# or, after pip install -e .
xray path/to/project --open
```

Options:

```
-o, --out FILE      where to write the report (default xray-report.html)
--dir-depth N       path segments used to group nodes (default 1)
--exclude GLOB      skip paths (repeatable)
--json FILE         also dump the raw graph
--csv FILE          write per-file metrics as csv
--summary           print a short architecture summary
--llm               let --summary call a model if a key is configured
--open              open the report in a browser
```

Run it on itself to see what the output looks like:

```bash
python -m xray . --out demo.html
```

### Docker

```bash
docker compose up --build
```

The container scans the current directory (`/src`, read-only) and writes
`out/xray-report.html`. That is the usual way to run it on a machine without a
Python setup.

## Ignoring paths

Drop a `.xrayignore` in the repository root, one glob per line:

```
legacy/*
**/generated/**
*.min.js
```

Comments start with `#`. `--exclude` adds patterns for a single run.
`node_modules`, `venv`, `dist`, `build`, `__pycache__` and similar directories
are always skipped.

## What it does

**Parsing.** Python files go through `ast`, so imports, classes, functions and
line numbers are accurate. JavaScript/TypeScript, C/C++, Java, Go and Rust are
parsed with small regexes. That is enough to pull out relative imports,
`#include`s and `use`/`mod` statements, not enough to be a real compiler
frontend.

**Resolution.** Relative imports are resolved against the file on disk, with
the usual extension and `index.*` fallbacks. Python absolute imports are matched
against a map of module paths built from the files that were scanned. Go imports
a package, so an import edge points at the first file in the target package.
Bare npm packages and standard library imports are ignored, since they are not in
the graph.

**Cycles.** Tarjan's algorithm runs over the file graph. Every strongly
connected component with more than one file is a circular dependency, and the
edges inside it are drawn in red. The cycle list shows one real path through the
group, not just its members in alphabetical order.

**Blast radius.** Click a file and hit the button in the drawer. The report does
a reverse BFS over the import edges and colours each affected file by how many
hops away it is. `copy path` puts the relative path on the clipboard.

**Search.** Matches file paths and symbol names. A symbol hit shows the matching
function or class under the path, so you can find `load_config` without knowing
which file it lives in.

**Churn.** If `.git` exists, one `git log --numstat`-style pass counts commits
per file and records the last commit time. The churn colour mode turns that into
a heatmap.

## Report controls

| Action | |
| --- | --- |
| drag background | pan |
| scroll | zoom at the cursor |
| drag node | move it around |
| click node | open the drawer |
| ⌘K / Ctrl+K | focus search |
| `fit` | re-frame the graph |
| `cyclic groups` | list every cycle, click one to frame it |
| `hotspots` | most-imported and most-churned files |
| `png` | download the current canvas as an image |
| Escape | clear selection |

Colour modes are folder (default), churn, fan-in and fan-out. The `cluster`
checkbox adds a pull toward each folder's anchor so groups separate visually.
The other two checkboxes hide isolated files or show only files involved in
cycles.

## Summary

```bash
python -m xray . --summary
```

Prints a paragraph about size, the most-imported modules, cycles and churn. It
is generated from the graph, no network call.

With `--llm`, the same facts are sent to OpenAI or OpenRouter when
`OPENAI_API_KEY` or `OPENROUTER_API_KEY` is set. If the call fails or no key is
present, it silently falls back to the heuristic text.

## Layout

```
xray/
  cli.py        argparse, reads/writes files
  scan.py       walking, parsing, import resolution, git churn
  graph.py      Tarjan SCCs, fan-in/out, directory grouping
  report.py     loads the template and inlines the JSON
  summary.py    heuristic or optional LLM paragraph
  viewer.html   the whole frontend, canvas + vanilla JS
```

## Numbers from the self-scan

```
$ python -m xray .
scanning ...\repo-xray ...
  7 files, 5 edges, 948 loc, 0 circular group(s)
wrote xray-report.html
```

Six files and four edges, because the tool is small. On a real repo the
interesting part is usually which modules sit in the middle of everything, and
which folders have quiet cycles that nobody noticed.

## Limits

- Regex parsing for anything that is not Python. Expect missed imports with
  dynamic `require()`, build-tool aliases, or Rust macros that generate modules.
- Go and Rust resolve to files inside the scanned tree. Module paths that point
  outside the repo (the standard library, vendored modules) are skipped.
- Layout is a plain O(n²) force simulation. Past a few thousand files it gets
  slow; the report caps warmup ticks but still draws every node.
- No tsconfig path aliases, no webpack aliases, no compiled languages.
- The graph is file level. Symbol-level edges would need a much bigger parser.
