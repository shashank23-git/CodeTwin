"""Create a portable desktop distribution from a fixed set of runtime files."""
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "releases" / "CodeTwin-Desktop.zip"
FILES = (
    "Start-CodeTwin.cmd", "Start-CodeTwin.command",
    "desktop.py", "desktop-backend.js", "desktop-recorder.js", "live-review.js", "exercise-history.js", "impact.js", "repair.js",
    "adaptive-hints.js", "mistake-memory.js", "npm-project.js", "framework-worker.js",
    "recovery-support.js", "node-files.js", "node-worker.js", "node-replay.js",
    "java-files.js", "java-support.js", "java-worker.js", "java-replay.js",
    "source-files.js", "scope-report.js", "source-scope.js",
    "claude-skill/desktop-hooks/claude-hook.js",
    "claude-skill/desktop-hooks/claude-channel.js",
    "claude-skill/desktop-hooks/claude-evidence.js",
    "core.js", "engine.js", "history.js", "worker.js", "bridge.py",
    "replay.py", "runner.py", "scope_review.py", "apply.js", "incidents.js", "patterns.js", "comparison-change.js",
    "example.js", "fixture.json", "exercise.py", "exercise_cases.py", "deviation.py",
    "flow_index.py", "logic_path.py", "path_model.py", "search_paths.py", "search_progress.py",
    "approach.py", "search_direction.py", "search_witness.py",
    "pattern_review.py", "window_progress.py", "pointer_progress.py", "stack_progress.py",
    "pair_lookup.py", "pair_loops.py",
    "recursion_progress.py", "dp_rows.py", "dp_rolling.py", "dp_series.py",
    "graph_progress.py", "dfs_progress.py",
    "backtrack_progress.py", "deque_progress.py", "greedy_progress.py", "heap_progress.py", "prefix_progress.py",
    "tree_progress.py", "list_progress.py", "list_reversal.py",
    "demo/checkout.py",
    "demo/pricing.py", "demo/test_checkout.py", "exercises/student.py",
    "js-demo/pricing.js", "js-demo/pricing.test.js",
    "ts-demo/pricing.ts", "ts-demo/pricing.test.ts",
    "java-demo/Pricing.java", "java-demo/PricingTest.java",
    "react-demo/package.json", "react-demo/src/checkout/Delivery.tsx",
    "react-demo/tests/delivery.spec.tsx",
)


def build(root):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name in FILES:
            source = root / name
            if not source.is_file() or source.resolve() != source:
                raise ValueError(f"Missing or redirected desktop file: {name}")
            # Preserve the native launcher endings on either build platform.
            data = source.read_bytes().replace(b"\r\n", b"\n")
            if name.endswith(".cmd"):
                data = data.replace(b"\n", b"\r\n")
            info = ZipInfo(f"CodeTwin-Desktop/{name}", (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
            archive.writestr(info, data, compress_type=ZIP_STORED)
    return buffer.getvalue()


if __name__ == "__main__":
    data = build(ROOT)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(data)
    print(f"Packaged {len(FILES)} files into {OUTPUT.name}")
