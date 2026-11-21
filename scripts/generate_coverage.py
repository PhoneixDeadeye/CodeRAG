import os
import sys
import ast
import json
from pathlib import Path
from typing import Set, Dict

# Ensure project root is in path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

APP_DIR = ROOT_DIR / "app"

# Global set to store executed (filename, lineno)
executed_lines: Dict[str, Set[int]] = {}


def trace_calls(frame, event, arg):
    if event == "line":
        filename = frame.f_code.co_filename
        # Check if file is in app/
        if filename.startswith(str(APP_DIR)):
            norm_path = os.path.normpath(filename)
            lineno = frame.f_lineno
            if norm_path not in executed_lines:
                executed_lines[norm_path] = set()
            executed_lines[norm_path].add(lineno)
    return trace_calls


def get_executable_lines(file_path: Path) -> Set[int]:
    """Extract executable line numbers from Python file using AST."""
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file_path))
    except Exception:
        return set()

    lines = set()
    for node in ast.walk(tree):
        # Exclude module/class/function docstrings
        if isinstance(node, (ast.stmt, ast.expr)):
            # If node is an Expr with a constant string (docstring), skip it
            if (
                isinstance(node, ast.Expr)
                and isinstance(getattr(node, "value", None), ast.Constant)
                and isinstance(node.value.value, str)
            ):
                continue
            if hasattr(node, "lineno"):
                lines.add(node.lineno)
    return lines


def run_coverage():
    import pytest

    print("=" * 60)
    print("STARTING TEST COVERAGE PROFILER (sys.settrace)")
    print("=" * 60)

    # Set up global trace
    sys.settrace(trace_calls)

    try:
        # Run pytest programmatically (excluding skipped e2e docker test for clean coverage)
        test_args = [
            "-q",
            "tests/test_api_health.py",
            "tests/test_async_db.py",
            "tests/test_auth.py",
            "tests/test_auth_flow.py",
            "tests/test_chat.py",
            "tests/test_config.py",
            "tests/test_ingest.py",
            "tests/test_ingest_pipeline.py",
            "tests/test_integration.py",
            "tests/test_rag_engine.py",
            "tests/test_rate_limiter.py",
            "tests/test_repos.py",
            "tests/test_security.py",
            "tests/test_sessions.py",
            "tests/test_streaming.py",
            "tests/integration/test_rag_flow.py",
            "tests/integration/test_rate_limit_integration.py",
            "tests/integration/test_streaming_mock.py",
        ]
        ret_code = pytest.main(test_args)
    finally:
        sys.settrace(None)

    print("\npytest finished with exit code:", ret_code)
    print("Analyzing line execution across app/ directory...")

    report = {}
    total_executable = 0
    total_executed = 0

    all_py_files = sorted(APP_DIR.glob("**/*.py"))

    for py_file in all_py_files:
        norm_path = os.path.normpath(str(py_file))
        rel_path = os.path.relpath(norm_path, str(ROOT_DIR)).replace("\\", "/")

        # Skip __init__.py files with 0 or few lines
        exec_lines = get_executable_lines(py_file)
        if not exec_lines:
            continue

        hit_lines = executed_lines.get(norm_path, set()) & exec_lines
        missed_lines = sorted(exec_lines - hit_lines)

        file_executable = len(exec_lines)
        file_executed = len(hit_lines)
        coverage_pct = (
            round((file_executed / file_executable) * 100, 1)
            if file_executable > 0
            else 100.0
        )

        total_executable += file_executable
        total_executed += file_executed

        report[rel_path] = {
            "statements": file_executable,
            "executed": file_executed,
            "missed": len(missed_lines),
            "coverage_pct": coverage_pct,
            "missed_lines": missed_lines[:20],  # sample first 20 missed
        }

    overall_pct = (
        round((total_executed / total_executable) * 100, 1)
        if total_executable > 0
        else 0.0
    )

    summary = {
        "overall": {
            "total_statements": total_executable,
            "total_executed": total_executed,
            "total_missed": total_executable - total_executed,
            "coverage_percentage": overall_pct,
        },
        "modules": report,
    }

    out_file = ROOT_DIR / "coverage_report.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"\nSaved coverage report to {out_file}")
    print(
        f"Overall Coverage: {overall_pct}% ({total_executed}/{total_executable} statements)"
    )

    # Print formatted table
    print("\n" + "=" * 75)
    print(f"{'Module File':<45} | {'Stmts':>6} | {'Miss':>5} | {'Coverage':>8}")
    print("-" * 75)
    for path, data in sorted(
        report.items(), key=lambda x: x[1]["coverage_pct"], reverse=True
    ):
        print(
            f"{path:<45} | {data['statements']:>6} | {data['missed']:>5} | {data['coverage_pct']:>7}%"
        )
    print("=" * 75)
    print(
        f"{'TOTAL':<45} | {total_executable:>6} | {total_executable - total_executed:>5} | {overall_pct:>7}%"
    )


if __name__ == "__main__":
    run_coverage()
