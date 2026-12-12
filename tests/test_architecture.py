"""Architecture invariant tests enforcing the 5-layer unidirectional DAG."""

import ast
import os
from pathlib import Path
import subprocess
import sys

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "yquoter"

# Allowed internal top-level package dependencies per layer.
_ALLOWED_DEPS = {
    "core": {"core"},
    "sources": {"core", "sources"},
    "analytics": {"core", "sources", "analytics"},
    "llm": {"core", "llm"},
    "reporting": {"core", "sources", "analytics", "llm", "reporting"},
    "interfaces": {"core", "sources", "analytics", "llm", "reporting", "interfaces"},
}


def _collect_yquoter_imports(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("yquoter"):
            imports.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("yquoter"):
                    imports.add(alias.name)
    return imports


def test_layered_dag_boundaries():
    """Verify every layered subpackage strictly respects downward-only imports."""
    for layer, allowed_layers in _ALLOWED_DEPS.items():
        layer_dir = SRC_ROOT / layer
        assert layer_dir.is_dir(), f"Expected layer directory missing: {layer_dir}"
        for py_file in layer_dir.rglob("*.py"):
            for mod in _collect_yquoter_imports(py_file):
                parts = mod.split(".")
                if len(parts) < 2:
                    continue
                target_layer = parts[1]
                if target_layer in _ALLOWED_DEPS:
                    assert target_layer in allowed_layers, (
                        f"Layer violation: {py_file.relative_to(SRC_ROOT)} imports '{mod}' "
                        f"(layer '{layer}' may only depend on {sorted(allowed_layers)})"
                    )


def test_registry_has_no_concrete_source_imports():
    """sources/registry.py must stay decoupled from concrete data source modules."""
    registry_file = SRC_ROOT / "sources" / "registry.py"
    imports = _collect_yquoter_imports(registry_file)
    for mod in imports:
        assert "spider" not in mod and "tushare" not in mod, (
            f"Circular/concrete coupling found in registry.py: {mod}"
        )


def test_reporting_and_interfaces_never_import_spider_directly():
    """Reporting and interfaces layers must route through dispatcher, never spider."""
    for layer in ("reporting", "interfaces"):
        for py_file in (SRC_ROOT / layer).rglob("*.py"):
            imports = _collect_yquoter_imports(py_file)
            for mod in imports:
                assert "spider" not in mod, (
                    f"{py_file.relative_to(SRC_ROOT)} must not import spider directly: {mod}"
                )


def test_import_yquoter_has_no_cwd_side_effects(tmp_path):
    """Bare ``import yquoter`` must not create .log or .cache directories in cwd."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_ROOT.parent)
    result = subprocess.run(
        [sys.executable, "-c", "import yquoter; print(yquoter.__version__)"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() != ""
    assert list(tmp_path.iterdir()) == [], f"Unexpected cwd side effects: {list(tmp_path.iterdir())}"
