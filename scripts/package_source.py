#!/usr/bin/env python3
"""Build a local source archive for the submission preflight."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ".env.example", ".gitignore", "README.md", "HANDOVER.md", "code_artifact.md",
    "client/.prettierignore", "client/eslint.config.mjs", "client/index.html",
    "client/package.json", "client/pnpm-lock.yaml", "client/pnpm-workspace.yaml",
    "client/tsconfig.json", "client/vite.config.ts",
    "coffee-director-server/pyproject.toml", "coffee-director-server/uv.lock",
    "coffee-director-server/storage/raw/.gitkeep", "coffee-director-server/storage/normalized/.gitkeep",
    "coffee-director-server/storage/flow_inbox/.gitkeep", "coffee-director-server/storage/shots/.gitkeep",
    "coffee-director-server/storage/audio/.gitkeep", "coffee-director-server/storage/exports/.gitkeep",
    "server/storage/.gitkeep", "server/data/bgm_catalog/.gitkeep", "server/data/sfx_catalog/.gitkeep",
)
TREES = (
    "client/src", "client/public", "docs", "scripts", "server/assets/fonts", "server/data", "server/scripts",
    "coffee-director-server/app", "coffee-director-server/skills", "coffee-director-server/tests",
)
SOURCE_SUFFIXES = {
    ".css", ".jpg", ".json", ".md", ".mp3", ".mp4", ".py", ".sh",
    ".svg", ".ts", ".tsx", ".ttf", ".txt", ".wav",
}
LEGACY_FONTS = {
    Path("server/assets/fonts/NotoSansSC.ttf"),
    Path("server/assets/fonts/OFL.txt"),
}


def include(path: Path) -> bool:
    return (
        (ROOT / path).is_file()
        and path.suffix in SOURCE_SUFFIXES
        and path not in LEGACY_FONTS
        and not path.is_relative_to(Path("client/public/demo/bgm"))
        and path.parts[:3] not in {("server", "data", "bgm_catalog"), ("server", "data", "sfx_catalog")}
        and not any(part.startswith(".") or part == "__pycache__" for part in path.parts)
    )


def package(output: Path) -> None:
    if output.suffix.lower() != ".zip":
        raise ValueError("The output path must end in .zip")
    entries = {Path(name) for name in FILES}
    for directory in TREES:
        for path in (ROOT / directory).rglob("*"):
            relative = path.relative_to(ROOT)
            if include(relative) and path.resolve().is_relative_to(ROOT):
                entries.add(relative)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=".source-", suffix=".zip", delete=False) as file:
        temporary = Path(file.name)
    try:
        with ZipFile(temporary, "w") as archive:
            for entry in sorted(entries):
                path = ROOT / entry
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"Expected a regular project file: {entry}")
                info = ZipInfo(entry.as_posix())
                info.create_system = 3
                info.external_attr = (0o100755 if path.stat().st_mode & 0o111 else 0o100644) << 16
                archive.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED, compresslevel=6)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=lambda value: Path(value).expanduser().resolve())
    package(parser.parse_args().output)
