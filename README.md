# repo-xray

Point it at a repository and it writes one HTML file you can open offline. The
report draws the file dependency graph, finds circular imports, and lets you see
what a file would take down with it if it changed.

No server, no database, no CDN. The graph data and the source previews are
inlined into the report, so it keeps working when you copy it somewhere else.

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
--json FILE         also dump the raw graph
--open              open the report in a browser
```

Run it on itself to see what the output looks like:

```bash
python -m xray . --out demo.html
```

## What it does

**Parsing.** Python files go through `ast`, so imports, classes, functions and
line numbers are accurate. JavaScript/TypeScript, C/C++ and Java are parsed with
small regexes. That is enough to pull out relative imports and `#include`s, not
enough to be a real compiler frontend.

**Resolution.** Relative imports are resolved against the file on disk, with
the usual extension and `index.*` fallbacks. Python absolute imports are matched
against a map of module paths built from the files that were scanned. Bare npm
packages and standard library imports are ignored, since they are not in the
graph.

**Cycles.** Tarjan's algorithm runs over the file graph. Every strongly
connected component with more than one file is a circular dependency, and the
edges inside it are drawn in red.

**Blast radius.** Click a file and hit the button in the drawer. The report does
a reverse BFS over the import edges and colours each affected file by how many
hops away it is.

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
| Escape | clear selection |

Colour modes are folder (default), churn, and fan-in. The two checkboxes hide
isolated files or show only files involved in cycles.

## Layout

```
xray/
  cli.py        argparse, reads/writes files
  scan.py       walking, parsing, import resolution, git churn
  graph.py      Tarjan SCCs, fan-in/out, directory grouping
  report.py     loads the template and inlines the JSON
  viewer.html   the whole frontend, canvas + vanilla JS
```

## Numbers from the self-scan

```
$ python -m xray .
scanning ...\repo-xray ...
  6 files, 4 edges, 627 loc, 0 circular group(s)
wrote xray-report.html
```

Six files and four edges, because the tool is small. On a real repo the
interesting part is usually which modules sit in the middle of everything, and
which folders have quiet cycles that nobody noticed.

## Limits

- Regex parsing for anything that is not Python. Expect missed imports with
  dynamic `require()` or build-tool aliases.
- Layout is a plain O(n²) force simulation. Past a few thousand files it gets
  slow; the report caps warmup ticks but still draws every node.
- No tsconfig path aliases, no webpack aliases, no compiled languages.
- The graph is file level. Symbol-level edges would need a much bigger parser.
