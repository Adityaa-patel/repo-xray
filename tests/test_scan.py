from pathlib import Path

from xray.graph import analyze
from xray.scan import scan


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_resolves_python_go_and_rust(tmp_path: Path) -> None:
    write(tmp_path / "a.py", "from b import thing\n\n\ndef alpha():\n    return thing\n")
    write(tmp_path / "b.py", "from a import alpha\n\n\ndef thing():\n    return alpha\n")
    write(
        tmp_path / "main.go",
        'package main\n\nimport (\n    "fmt"\n    "example.com/app/util"\n)\n\n'
        "func main() {\n    fmt.Println(util.Value)\n}\n",
    )
    write(tmp_path / "util" / "util.go", "package util\n\nconst Value = 42\n")
    write(tmp_path / "main.rs", "mod util;\n\nuse crate::util::Thing;\n\nfn main() {}\n")
    write(tmp_path / "util.rs", "pub struct Thing;\n")

    data = analyze(scan(tmp_path))
    edges = {(edge["source"], edge["target"]) for edge in data["edges"]}

    assert ("a.py", "b.py") in edges
    assert ("b.py", "a.py") in edges
    assert ("main.go", "util/util.go") in edges
    assert ("main.rs", "util.rs") in edges
    assert data["cycles"] == [["a.py", "b.py"]]


def test_xrayignore_removes_files(tmp_path: Path) -> None:
    write(tmp_path / "keep.py", "import os\n")
    write(tmp_path / "skip" / "drop.py", "import os\n")
    write(tmp_path / ".xrayignore", "skip/*\n")

    data = scan(tmp_path)
    assert [file["id"] for file in data["files"]] == ["keep.py"]


def test_max_files_sets_truncated(tmp_path: Path) -> None:
    for index in range(5):
        write(tmp_path / f"file{index}.py", "import os\n")

    data = scan(tmp_path, max_files=2)
    assert len(data["files"]) == 2
    assert data["truncated"] is True


def test_symbol_line_numbers(tmp_path: Path) -> None:
    write(tmp_path / "sample.py", "\n\nclass Thing:\n    def method(self):\n        pass\n")
    data = scan(tmp_path)
    symbols = data["files"][0]["symbols"]
    kinds = {symbol["name"]: symbol["line"] for symbol in symbols}
    assert kinds["Thing"] == 3
    assert kinds["Thing.method"] == 4
