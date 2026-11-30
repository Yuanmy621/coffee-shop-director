#!/usr/bin/env python3
"""Rebuild the workbench mock clips from the bundled demo photographs."""

import argparse
import subprocess
from pathlib import Path

DEMO = Path(__file__).resolve().parents[1] / "client" / "public" / "demo"


def ffmpeg(binary: str, *arguments: str) -> None:
    subprocess.run([binary, "-hide_banner", "-loglevel", "error", "-y", *arguments], check=True)


def render_clips(binary: str) -> None:
    output = DEMO / "clips"
    output.mkdir(parents=True, exist_ok=True)
    plans = [
        ("pour", "min(zoom+0.00055,1.1)", "iw/2-iw/zoom/2", "ih*0.44-ih/zoom/2"),
        ("product", "min(zoom+0.0008,1.16)", "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"),
        ("studio", "if(eq(on,0),1.11,max(1.01,zoom-0.00048))", "iw/2-iw/zoom/2", "ih/2-ih/zoom/2"),
        ("product", "if(eq(on,0),1.09,max(1.01,zoom-0.00035))", "iw/2-iw/zoom/2", "ih*0.53-ih/zoom/2"),
    ]
    for index, (image, zoom, x, y) in enumerate(plans, 1):
        crop = "crop='min(iw,ih*9/16)':'min(ih,iw*16/9)'"
        filters = f"{crop},scale=1440:2560,zoompan=z='{zoom}':x='{x}':y='{y}':d=240:s=540x960:fps=30"
        ffmpeg(
            binary, "-i", str(DEMO / f"{image}-original.jpg"), "-vf", filters,
            "-frames:v", "240", "-an", "-c:v", "libx264", "-crf", "23",
            "-preset", "fast", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(output / f"shot_{index}.mp4"),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    options = parser.parse_args()
    render_clips(options.ffmpeg)
