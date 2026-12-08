"""Graph metrics: fan-in/out, strongly connected components, directories.

Tarjan is implemented by hand so the tool stays dependency free. Iterative would
be safer for very deep graphs, but a recursion limit bump handles the repos this
is meant for (a few thousand files at most).
"""

from __future__ import annotations

from collections import defaultdict


def strongly_connected_components(nodes: list[str], adjacency: dict[str, list[str]]) -> list[list[str]]:
    """Iterative Tarjan, so a very deep import chain cannot blow the C stack."""
    counter = 0
    index: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []

    for root in nodes:
        if root in index:
            continue

        index[root] = lowlink[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work: list[tuple[str, object]] = [(root, iter(adjacency.get(root, ())))]

        while work:
            node, neighbours = work[-1]
            advanced = False

            for neighbour in neighbours:  # type: ignore[union-attr]
                if neighbour not in index:
                    index[neighbour] = lowlink[neighbour] = counter
                    counter += 1
                    stack.append(neighbour)
                    on_stack.add(neighbour)
                    work.append((neighbour, iter(adjacency.get(neighbour, ()))))
                    advanced = True
                    break
                if neighbour in on_stack:
                    lowlink[node] = min(lowlink[node], index[neighbour])

            if advanced:
                continue

            work.pop()
            if work:
                parent = work[-1][0]
                lowlink[parent] = min(lowlink[parent], lowlink[node])

            if lowlink[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(component)

    return components


def directory_of(path: str, depth: int = 1) -> str:
    parts = path.split("/")
    if len(parts) <= 1:
        return "."
    return "/".join(parts[: min(depth, len(parts) - 1)])


def simple_cycle(component: list[str], adjacency: dict[str, list[str]]) -> list[str]:
    """Return one real cycle through the component, for display.

    The SCC itself is the full group; this is only the path shown in the UI.
    """
    members = set(component)
    if len(component) < 2:
        return list(component)

    start = component[0]
    stack = [(start, [start], {start})]
    while stack:
        node, path, seen = stack.pop()
        for neighbour in adjacency.get(node, ()):
            if neighbour == start and len(path) > 1:
                return path + [start]
            if neighbour in members and neighbour not in seen:
                stack.append((neighbour, path + [neighbour], seen | {neighbour}))
    return list(component) + [component[0]]


def analyze(data: dict, dir_depth: int = 1) -> dict:
    nodes = [file["id"] for file in data["files"]]
    adjacency: dict[str, list[str]] = defaultdict(list)
    reverse: dict[str, list[str]] = defaultdict(list)

    for edge in data["edges"]:
        adjacency[edge["source"]].append(edge["target"])
        reverse[edge["target"]].append(edge["source"])

    components = strongly_connected_components(nodes, adjacency)
    component_of: dict[str, int] = {}
    cycles: list[list[str]] = []
    cycle_paths: list[list[str]] = []

    for component_id, component in enumerate(components):
        for node in component:
            component_of[node] = component_id
        if len(component) > 1:
            cycles.append(sorted(component))
            cycle_paths.append(simple_cycle(component, adjacency))

    cycle_edges = set()
    cycle_members = {node for cycle in cycles for node in cycle}
    for edge in data["edges"]:
        if edge["source"] in cycle_members and edge["target"] in cycle_members:
            if component_of.get(edge["source"]) == component_of.get(edge["target"]):
                cycle_edges.add((edge["source"], edge["target"]))

    metrics: dict[str, dict] = {}
    for file in data["files"]:
        node = file["id"]
        fan_in = len(reverse.get(node, ()))
        fan_out = len(adjacency.get(node, ()))
        metrics[node] = {
            "fan_in": fan_in,
            "fan_out": fan_out,
            "degree": fan_in + fan_out,
            "isolated": fan_in + fan_out == 0,
            "directory": directory_of(node, dir_depth),
            "scc": component_of.get(node, -1),
            "in_cycle": node in cycle_members,
        }

    for file in data["files"]:
        file.update(metrics[file["id"]])

    languages: dict[str, int] = defaultdict(int)
    loc_by_language: dict[str, int] = defaultdict(int)
    for file in data["files"]:
        languages[file["language"]] += 1
        loc_by_language[file["language"]] += file["loc"]

    data["cycles"] = cycles
    data["cycle_paths"] = cycle_paths
    data["cycle_edges"] = [{"source": s, "target": t} for s, t in sorted(cycle_edges)]
    data["stats"] = {
        "files": len(data["files"]),
        "edges": len(data["edges"]),
        "loc": sum(f["loc"] for f in data["files"]),
        "cycles": len(cycles),
        "isolated": sum(1 for m in metrics.values() if m["isolated"]),
        "languages": dict(sorted(languages.items(), key=lambda kv: -kv[1])),
        "loc_by_language": dict(sorted(loc_by_language.items(), key=lambda kv: -kv[1])),
    }
    return data
