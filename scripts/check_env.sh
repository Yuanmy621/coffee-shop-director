#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "缺少必需命令：$1（$2）" >&2
    exit 1
  fi
}

require_cmd node "需要 Node.js 22.13 或更高版本"
require_cmd uv "请先安装 uv 管理 Python 依赖"

if command -v pnpm >/dev/null 2>&1; then
  pnpm_cmd=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  pnpm_cmd=(corepack pnpm)
else
  echo "缺少必需命令：pnpm（或启用 corepack）" >&2
  exit 1
fi

node -e '
const [major, minor] = process.versions.node.split(".").map(Number);
if (major < 22 || (major === 22 && minor < 13)) {
  console.error("pnpm 11 需要 Node.js 22.13 或更高版本");
  process.exit(1);
}
'
pnpm_version="$(cd "$root/client" && "${pnpm_cmd[@]}" -v)"
printf 'Node %s · pnpm %s · %s\n' "$(node -v)" "$pnpm_version" "$(uv --version)"

cd "$root/coffee-director-server"
uv run --locked --no-sync python - <<'CHECK'
import asyncio
import importlib.util
import sys

from app.audio_catalog import audio_catalog
from app.config import Settings
from app.media import MediaError, run_command

async def main():
    settings = Settings()
    print(f"Python {sys.version.split()[0]} · FastAPI :{settings.server_port}")
    required = {"overlay", "fade", "loudnorm", "amix", "adelay", "xfade", "boxblur", "convolution", "gblur", "atempo"}
    try:
        filters = (await run_command(settings.ffmpeg_bin, "-hide_banner", "-filters", timeout=12)).decode()
        codecs = (await run_command(settings.ffmpeg_bin, "-hide_banner", "-encoders", timeout=12)).decode()
        await run_command(settings.ffprobe_bin, "-version", timeout=8)
        missing = [name for name in sorted(required) if not any(
            len(line.split()) > 1 and line.split()[1] == name for line in filters.splitlines()
        )]
        missing += [name for name in ("libx264", "aac") if name not in codecs]
    except MediaError as problem:
        print(problem)
        return 1
    font = (settings.coffee_fonts_root / "NotoSerifSC.ttf").is_file()
    catalog = audio_catalog(settings.coffee_audio_root)
    bgm = sum(item["file_exists"] for item in catalog["bgm_catalog"])
    sfx = sum(item["file_exists"] for item in catalog["sfx_catalog"])
    print(f"FFmpeg / FFprobe {'通过' if not missing else '缺少 ' + ', '.join(missing)}")
    print(f"杂志尾标字体 {'通过' if font else '缺失'} · 可用音乐 {bgm}/11 · 可用音效 {sfx}/8")
    print(f"拍摄 {settings.flow_runner_mode}")
    if settings.flow_runner_mode == "flow_playwright":
        has_adapter = importlib.util.find_spec("playwright") is not None
        configured = bool(settings.flow_chrome_profile and settings.flow_chrome_profile.is_dir()
                          and settings.flow_project_url)
        print(f"Flow 自动化 {'已配置' if has_adapter and configured else '将使用手动回传'}")
    return 0 if not missing and font else 1

raise SystemExit(asyncio.run(main()))
CHECK
