#!/usr/bin/env python3
"""Generate original, deterministic coffee audio fixtures through FFmpeg."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
BASS_NOTES = (130.81, 146.83, 110.00, 123.47, 116.54, 130.81, 138.59, 103.83, 155.56, 146.83, 130.81)
NOISE = "random(0)*2-1"


def _source(expression: str, duration: float) -> str:
    return f"aevalsrc=exprs='{expression}':sample_rate=44100:duration={duration:.4f}"


def _music(index: int, bpm: float, hook_start: float, style: str) -> tuple[str, str]:
    beat = 60 / bpm
    phase = (-hook_start) % (4 * beat)
    beat_phase = f"mod(t+{phase:.9f},{beat:.9f})"
    bass_phase = f"mod(t+{phase:.9f},{2 * beat:.9f})"
    bar_phase = f"mod(t+{phase:.9f},{4 * beat:.9f})"
    cycle_phase = f"mod(t+{phase:.9f},{8 * beat:.9f})"
    chord = f"if(lt({cycle_phase},{4 * beat:.9f}),{BASS_NOTES[index]:.4f},{BASS_NOTES[index] / 1.1225:.4f})"
    bass = f"0.20*sin(PI*{chord}*t)*(1-exp(-95*{bass_phase}))*exp(-2.8*{bass_phase})"
    harmony = (
        f"(0.065*sin(2*PI*{chord}*t)+0.035*sin(2*PI*{chord}*1.4983*t)"
        f"+0.028*sin(2*PI*{chord}*1.7818*t))*sin(PI*{bar_phase}/{4 * beat:.9f})"
    )
    accent_gain = {"fresh_healing": 0.082, "warm_film": 0.059, "flash_promo": 0.142}[style]
    pulse = f"{accent_gain}*sin(2*PI*51*t)*(1-exp(-210*{beat_phase}))*exp(-18*{beat_phase})"
    keys = (
        f"0.047*sin(2*PI*{chord}*2*{beat_phase})"
        f"*(1-exp(-28*{beat_phase}))*exp(-5*{beat_phase})"
    )
    duration = max(40, hook_start + 31)
    effects = f"highpass=f=36,lowpass=f=3400,afade=t=in:d=0.18,afade=t=out:st={duration - 0.8:.4f}:d=0.8"
    return _source(f"{bass}+{harmony}+{pulse}+{keys}", duration), effects


def _impact(frequency: int, onset: float, decay: float) -> str:
    phase = f"(t-{onset:.4f})"
    return f"gte(t,{onset:.4f})*sin(2*PI*{frequency}*{phase})*exp(-{decay}*{phase})"


def _sound(identifier: str) -> tuple[str, str]:
    recipes = {
        "sfx_ice_clink": (
            0.58, f"0.55*{_impact(2270, 0.017, 28)}+0.21*{_impact(3663, 0.07, 33)}+0.12*{_impact(1917, 0.15, 39)}",
            1000, 5500, 0.006, 0.13,
        ),
        "sfx_liquid_pour": (
            1.94, f"({NOISE})*(0.30+0.055*sin(2*PI*18*t))+0.06*sin(2*PI*226*t)*sin(2*PI*6*t)",
            270, 1950, 0.13, 0.37,
        ),
        "sfx_espresso_extract": (
            1.82, f"0.23*sin(2*PI*91*t)+0.11*sin(2*PI*183*t)+({NOISE})*(0.15+0.04*sin(2*PI*24*t))",
            66, 1450, 0.09, 0.26,
        ),
        "sfx_milk_steam": (
            1.71, f"({NOISE})*(0.31+0.067*sin(2*PI*11*t))",
            650, 3400, 0.07, 0.27,
        ),
        "sfx_cup_wood_set": (
            0.52, f"0.44*{_impact(122, 0.024, 32)}+0.23*{_impact(238, 0.027, 41)}+0.08*{_impact(963, 0.11, 47)}",
            76, 1600, 0.009, 0.12,
        ),
        "sfx_fizz_bubbles": (
            1.48, f"({NOISE})*(0.20+0.11*pow(sin(2*PI*28*t),4))",
            1100, 4900, 0.09, 0.30,
        ),
        "sfx_whip_whoosh": (
            0.54, f"0.30*({NOISE})+0.15*sin(2*PI*(118*t-83*t*t))",
            76, 1800, 0.105, 0.26,
        ),
        "sfx_cafe_ambience": (
            3.2, f"0.12*({NOISE})+0.026*sin(2*PI*81*t)+0.021*sin(2*PI*128*t)",
            61, 820, 0.34, 0.53,
        ),
    }
    length, expression, highpass, lowpass, attack, release = recipes[identifier]
    seeded = f"if(eq(n,0),st(0,42829),0);{expression}"
    effects = (
        f"highpass=f={highpass},lowpass=f={lowpass},"
        f"afade=t=in:d={attack:.4f},afade=t=out:st={length - release:.4f}:d={release:.4f}"
    )
    return _source(seeded, length), effects


def _render(ffmpeg: str, destination: Path, source: str, effects: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, prefix=".audio-", suffix=destination.suffix, delete=False) as buffer:
        temporary = Path(buffer.name)
    try:
        encoding = ["-c:a", "libmp3lame", "-b:a", "96k"] if destination.suffix == ".mp3" else ["-c:a", "pcm_s16le"]
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
             "-f", "lavfi", "-i", source, "-af", effects, "-ar", "44100", "-ac", "2",
             *encoding, str(temporary)],
            check=True,
        )
        temporary.chmod(0o644)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA_ROOT, help="音频输出根目录（默认 server/data）")
    parser.add_argument("--ffmpeg", default=os.environ.get("FFMPEG_BIN", "ffmpeg"))
    parser.add_argument("--force", action="store_true", help="重新生成已有占位，保留原版文件")
    options = parser.parse_args()
    base = options.data_dir.expanduser().resolve()
    for kind in ("bgm", "sfx"):
        records = json.loads((DATA_ROOT / f"{kind}_catalog.json").read_text(encoding="utf-8"))
        for index, record in enumerate(records):
            relative = Path(record["file_path"])
            original = base / relative
            if original.is_file() and original.stat().st_size:
                print(f"已有原版 {original}")
                continue
            destination = base / "_placeholders" / relative
            if not destination.is_file() or not destination.stat().st_size or options.force:
                if kind == "bgm":
                    source, effects = _music(index, record["bpm"], record["hook_start_sec"], record["style_tags"][0])
                else:
                    source, effects = _sound(record["id"])
                _render(options.ffmpeg, destination, source, effects)
                print(f"已合成本地占位 {destination}")
            print(f"待放置原版 {original}")


if __name__ == "__main__":
    main()
