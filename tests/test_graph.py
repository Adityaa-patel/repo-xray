from xray.graph import analyze, simple_cycle, strongly_connected_components


def test_finds_a_simple_cycle() -> None:
    adjacency = {"a": ["b"], "b": ["c"], "c": ["a"], "d": []}
    components = strongly_connected_components(["a", "b", "c", "d"], adjacency)
    cycles = [sorted(component) for component in components if len(component) > 1]
    assert cycles == [["a", "b", "c"]]

    path = simple_cycle(["a", "b", "c"], adjacency)
    assert path[0] == path[-1]
    assert set(path) == {"a", "b", "c"}


def test_handles_a_deep_chain_without_recursion_errors() -> None:
    nodes = [f"f{index}" for index in range(4000)]
    adjacency = {nodes[index]: [nodes[index + 1]] for index in range(len(nodes) - 1)}
    components = strongly_connected_components(nodes, adjacency)
    assert len(components) == len(nodes)


def test_fan_in_and_out() -> None:
    data = {
        "files": [
            {"id": "app.py", "language": "python", "loc": 20},
            {"id": "db.py", "language": "python", "loc": 10},
            {"id": "util.py", "language": "python", "loc": 5},
        ],
        "edges": [
            {"source": "app.py", "target": "db.py", "kinds": ["import"]},
            {"source": "db.py", "target": "util.py", "kinds": ["import"]},
        ],
    }
    analyze(data)
    files = {file["id"]: file for file in data["files"]}
    assert files["db.py"]["fan_in"] == 1
    assert files["db.py"]["fan_out"] == 1
    assert files["util.py"]["isolated"] is False
    assert data["stats"]["cycles"] == 0
