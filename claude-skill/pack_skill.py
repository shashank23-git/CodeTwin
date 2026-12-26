"""Bundle the Claude Code skill and its local runtime without workspace data."""
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

SKILL = Path(__file__).resolve().parent
ROOT = SKILL.parent
OUTPUT = ROOT / "releases" / "CodeTwin-Claude-Skill.zip"
RUNTIME = (
    "npm-project.js", "framework-worker.js",
    "recovery-support.js", "node-files.js", "node-worker.js", "node-replay.js",
    "java-files.js", "java-support.js", "java-worker.js", "java-replay.js",
    "source-files.js", "scope-report.js", "source-scope.js",
    "core.js", "engine.js", "worker.js", "scope_review.py", "bridge.py",
    "replay.py", "runner.py", "example.js", "fixture.json",
)


def main():
    files = {"SKILL.md": SKILL / "SKILL.md", "codetwin.js": SKILL / "codetwin.js"}
    files.update({f"runtime/{name}": ROOT / name for name in RUNTIME})
    bundle = BytesIO()
    with ZipFile(bundle, "w") as archive:
        for name, source in files.items():
            info = ZipInfo(f"codetwin/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            # Avoid compression differences between system zlib versions.
            archive.writestr(info, source.read_bytes().replace(b"\r\n", b"\n"), compress_type=ZIP_STORED)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(bundle.getvalue())
    print(f"Packaged {len(files)} files into {OUTPUT.name}")


if __name__ == "__main__":
    main()
