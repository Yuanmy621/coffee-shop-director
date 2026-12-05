"""Assemble the locked four-shot portrait edit using the stored transition plan."""

import asyncio
import json
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFont

from app.audio_catalog import bgm_record, resolve_audio, sfx_file_record, sfx_record
from app.config import Settings
from app.media import MediaError, probe, public_url, resolve_media, run_command, stream_info
from app.pipeline.s1_salt_lake import SALT_LAKE_SHORE
from app.pipeline.s2_director import beat_aligned_boundaries, take_frame_plan
from app.pipeline.s3_prompt_compiler import is_salt_lake
from app.schemas import (
    ExportJob,
    MediaSource,
    Project,
    Shot,
    ShotRevision,
    SocialCopy,
    Transition,
    TransitionBlur,
)

FPS = 30
SAMPLE_RATE = 48_000
AUDIO_FORMAT = f"aformat=sample_fmts=fltp:sample_rates={SAMPLE_RATE}:channel_layouts=stereo"
ENCODER = ("-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "4")
END_CARD_SECONDS = 2.5
NATURE_END_CARD_SECONDS = 2.2
END_CARD_FADE_SECONDS = 0.42
END_CARD_TOP = 1536
LOUDNESS = "loudnorm=I=-14:TP=-1.5:LRA=11"
PREVIOUS_SFX_IDS = {
    "steam_hiss.wav": "sfx_milk_steam",
    "whoosh_soft.wav": "sfx_whip_whoosh",
    "jazz_ambience.wav": "sfx_cafe_ambience",
}
BLUR_OPTIONS = re.compile(
    r"(?:boxblur=lr=(?P<radius>\d{1,2}):lp=(?P<passes>[1-3]):cr=\d{1,2}:cp=[0-3]"
    r"|gblur=sigma=\d{1,2}(?:\.\d{1,2})?:steps=[1-4])"
)
Progress = Callable[[str, int, str], Awaitable[None]]


@dataclass(frozen=True)
class Edit:
    shot: Shot
    start: int
    end: int
    path: Path
    stream: int
    revision: ShotRevision
    source_duration: float
    sar: float
    audio_stream: int | None
    audio_offset: float
    playback_rate: float = 1
    audio_duration: float | None = None

    @property
    def frames(self) -> int:
        return self.end - self.start

    @property
    def source(self) -> MediaSource:
        return self.revision.provider


@dataclass(frozen=True)
class Join:
    transition: Transition
    boundary: int
    left: int
    right: int
    shared_frame_url: str | None = None

    @property
    def duration(self) -> int:
        return self.left + self.right


@dataclass(frozen=True)
class MusicSource:
    path: Path
    start: float
    remaining: float
    credit: str


def _sar(stream: dict) -> float:
    try:
        left, right = map(int, (stream.get("sample_aspect_ratio") or "1:1").split(":"))
        return left / right if left > 0 and right > 0 else 1
    except ValueError:
        return 1


def _start_time(stream: dict) -> float:
    try:
        result = float(stream.get("start_time", 0))
    except (TypeError, ValueError):
        return 0
    return result if math.isfinite(result) else 0


def _preserve_end_beat(edit: Edit) -> Edit:
    if edit.frames > 1:
        rate = (edit.source_duration - 1 / FPS) / ((edit.frames - 1) / FPS)
        if rate > 0 and abs(rate - 1) * edit.frames >= 1:
            return replace(edit, playback_rate=rate)
    return edit


async def _edits(settings: Settings, project: Project, music: MusicSource | None = None) -> tuple[list[Edit], list[Join]]:
    shots = sorted(project.shots, key=lambda shot: shot.order)
    if [shot.order for shot in shots] != [1, 2, 3, 4]:
        raise MediaError("请先确认四个分镜及其顺序。")
    elapsed = 0.0
    boundaries = [0]
    for shot in shots:
        elapsed += shot.duration_sec
        end = round(elapsed * FPS)
        if boundaries[-1] >= end:
            raise MediaError(f"镜头 {shot.order:02d} 太短，至少保留一帧。")
        boundaries.append(end)
    if not 15 - 1e-6 <= elapsed <= 30 + 1e-6:
        raise MediaError("成片必须在 15–30 秒之间，请调整分镜时长。")
    if music:
        boundaries = beat_aligned_boundaries(
            project, boundaries, settings.coffee_audio_root, fps=FPS, loop_sec=music.remaining,
        )

    local_salt_lake = is_salt_lake(project, settings.coffee_skills_root)

    def uses_shot_frames(provider: MediaSource) -> bool:
        return provider != "mock" or local_salt_lake

    async def load(shot: Shot, schedule: tuple[int, int]) -> Edit:
        version = next((item for item in shot.revision_history if item.revision == shot.active_revision), None)
        if version is None:
            raise MediaError(f"镜头 {shot.order:02d} 还没有选中的视频版本，请先生成或导入。")
        if project.style == "nature_morph" and uses_shot_frames(version.provider):
            mode, end_frame = take_frame_plan(project, shot, local_salt_lake=local_salt_lake and version.provider == "mock")
            matches_current_frames = (
                shot.first_frame_ref and version.first_frame_ref == shot.first_frame_ref
                and version.generation_mode == mode and version.last_frame_ref == end_frame
                and (mode != "first_last_frame" or end_frame)
            )
            locked_hero = shot.role != "cta" or (
                shot.keyframe_track == "track_a_pixel_lock" and shot.outpaint_mask_url
            )
            if not matches_current_frames or not locked_hero:
                raise MediaError(f"镜头 {shot.order:02d} 的视频版本与当前关键帧不一致，请用当前关键帧重新拍摄或选择对应版本。")
        try:
            source = resolve_media(settings, version.video_url)
            metadata = await probe(settings, source)
            stream, source_duration = stream_info(metadata, "video")
        except MediaError as error:
            raise MediaError(f"镜头 {shot.order:02d} 的视频版本无法读取，请重新导入该镜。") from error
        native = next((entry for entry in metadata.get("streams", []) if entry.get("codec_type") == "audio"), None)
        offset = _start_time(native) - _start_time(stream) if native else 0
        audio_duration = None
        if native:
            try:
                _, audio_duration = stream_info(metadata, "audio")
            except MediaError:
                audio_duration = source_duration
        return Edit(
            shot, *schedule, source, stream["index"], version, source_duration, _sar(stream),
            native["index"] if native else None, offset, audio_duration=audio_duration,
        )

    ranges = zip(boundaries[:-1], boundaries[1:], strict=True)
    edits = list(await asyncio.gather(*(load(shot, span) for shot, span in zip(shots, ranges, strict=True))))
    transitions = {(entry.from_shot_id, entry.to_shot_id): entry for entry in project.transitions}
    if len(transitions) != len(edits) - 1:
        raise MediaError("转场数量与当前分镜顺序不一致，请刷新分镜带。")
    joins = []
    for index, (previous, following) in enumerate(zip(edits, edits[1:], strict=False)):
        entry = transitions.get((previous.shot.shot_id, following.shot.shot_id))
        if entry is None:
            raise MediaError("转场与当前分镜顺序不一致，请刷新分镜带。")
        frame_takes = uses_shot_frames(previous.source) and uses_shot_frames(following.source)
        paired = (
            entry.visual.requires_last_frame
            and frame_takes
            and previous.revision.generation_mode == "first_last_frame"
            and bool(previous.revision.last_frame_ref)
            and previous.revision.last_frame_ref == following.revision.first_frame_ref
        )
        shared_frame_url = None
        if entry.preset == "first_last_shared_frame" and frame_takes:
            if not paired:
                raise MediaError("第 2 镜尾帧和第 3 镜首帧必须共用 K3。请选择同一组 K3 拍摄的版本。")
            shared_frame_url = previous.revision.last_frame_ref
        if (project.style == "nature_morph" and uses_shot_frames(previous.source)) or paired or (
            previous.source != "mock" and entry.exit_cue
            and entry.exit_cue in previous.revision.compiled_veo_prompt
        ):
            # Keep the generated physical end beat when the take is longer than its edit span.
            edits[index] = _preserve_end_beat(previous)
        duration = max(1, round(entry.visual.duration_sec * FPS)) if entry.visual.xfade else 0
        left = min(duration // 2, previous.frames - 1)
        right = min(duration - duration // 2, following.frames - 1)
        joins.append(Join(entry, previous.end, left, right, shared_frame_url))
    if project.style == "nature_morph" and uses_shot_frames(edits[-1].source):
        edits[-1] = _preserve_end_beat(edits[-1])
    return edits, joins


def _ramp_expression(edit: Edit, incoming: Join | None, outgoing: Join | None, count: int) -> str:
    head = incoming.transition.visual.speed_ramp if incoming else None
    tail = outgoing.transition.visual.speed_ramp if outgoing else None
    if head is None and tail is None:
        return ""
    # The cubic maps each ramp's endpoints onto themselves and remains monotonic.
    # It speeds up at the cut, then compensates gently within the same fixed-duration window.
    time = "(PTS/1000)"
    position = time
    head_frames = min(round(head.after_sec * FPS), edit.frames // (2 if tail else 1)) if head else 0
    tail_frames = min(round(tail.before_sec * FPS), edit.frames - head_frames) if tail else 0
    if tail_frames:
        start = edit.frames - tail_frames
        p = f"(({time}-{start})/{tail_frames})"
        strength = 1 - 1 / tail.peak_rate
        position = f"if(between({time},{start},{edit.frames}),{time}+{strength:.8f}*{tail_frames}*{p}*{p}*(1-{p}),{position})"
    if head_frames:
        p = f"({time}/{head_frames})"
        strength = 1 - 1 / head.peak_rate
        position = f"if(lt({time},{head_frames}),{time}-{strength:.8f}*{head_frames}*{p}*(1-{p})*(1-{p}),{position})"
    return (
        f",settb=1/30000,setpts=N*1000,setpts='1000*({position})',fps={FPS},"
        f"tpad=stop_mode=clone:stop=2,trim=end_frame={count}"
    )


def _blur(effect: TransitionBlur, center: int, length: int) -> str:
    kernel = BLUR_OPTIONS.fullmatch(effect.filter)
    if not kernel:
        raise MediaError("转场使用了不受支持的模糊参数。")
    start = max(0, center - round(effect.before_sec * FPS))
    end = min(length - 1, center + round(effect.after_sec * FPS) - 1)
    if end < start:
        return ""
    gate = f":enable='between(n,{start},{end})'"
    if effect.axis is None or kernel["radius"] is None:
        return f",{effect.filter}{gate}"
    # A uniform row or column kernel applies the box blur along just the requested axis.
    radius = min(24, int(kernel["radius"]))
    if radius == 0:
        return ""
    weights = " ".join(["1"] * (2 * radius + 1))
    mode = "row" if effect.axis == "horizontal" else "column"
    return f",convolution=0m='{weights}':0mode={mode}{gate}" * int(kernel["passes"])


def _picture_filter(edits: list[Edit], joins: list[Join]) -> str:
    graph = []
    for index, edit in enumerate(edits):
        incoming = joins[index - 1] if index else None
        outgoing = joins[index] if index < len(joins) else None
        front = incoming.left if incoming else 0
        back = outgoing.right if outgoing else 0
        count = edit.frames + back
        length = front + count
        sar = f"scale=trunc(iw*{edit.sar:.8f}/2)*2:ih,setsar=1," if not math.isclose(edit.sar, 1) else ""
        timing = "PTS-STARTPTS" if edit.playback_rate == 1 else f"(PTS-STARTPTS)/{edit.playback_rate:.8f}"
        entry = f"tpad=start_mode=clone:start={front}," if front else ""
        blur = ""
        if incoming and incoming.transition.visual.blur:
            blur += _blur(incoming.transition.visual.blur, front, length)
        if outgoing and outgoing.transition.visual.blur:
            blur += _blur(outgoing.transition.visual.blur, front + edit.frames, length)
        graph.append(
            f"[{index}:{edit.stream}]settb=AVTB,setpts={timing},fps={FPS},{sar}"
            "scale=1080:1920:force_original_aspect_ratio=increase:force_divisible_by=2,"
            "crop=1080:1920,setsar=1,format=yuv444p,"
            f"tpad=stop_mode=clone:stop={count},trim=end_frame={count}"
            f"{_ramp_expression(edit, incoming, outgoing, count)},{entry}settb=1/{FPS},setpts=N"
            f"{blur}[cut{index}]"
        )
    previous = "[cut0]"
    for index, join in enumerate(joins, start=1):
        next_clip = f"[cut{index}]"
        active = f"[joined{index}]"
        if join.duration:
            duration = join.transition.visual.duration_sec
            if join.duration != max(1, round(duration * FPS)):
                duration = join.duration / FPS
            graph.append(
                f"{previous}{next_clip}xfade=transition={join.transition.visual.xfade}:"
                f"duration={duration:.8f}:offset={(join.boundary - join.left) / FPS:.8f}{active}"
            )
        else:
            graph.append(f"{previous}{next_clip}concat=n=2:v=1:a=0,settb=1/{FPS},setpts=N{active}")
        previous = active
    for index, join in enumerate((item for item in joins if item.shared_frame_url), start=len(edits)):
        # Put the identical authored K3 still on both sides of the hard cut.
        graph.append(f"[{index}:v]scale=1080:1920,setsar=1,format=yuva444p[shared{index}]")
        graph.append(
            f"{previous}[shared{index}]overlay=format=yuv444:"
            f"enable='between(n,{join.boundary - 1},{join.boundary})'[seam{index}]"
        )
        previous = f"[seam{index}]"
    graph.append(
        f"{previous}tpad=stop_mode=clone:stop=2,trim=end_frame={edits[-1].end},"
        f"settb=1/{FPS},setpts=N,format=yuv420p[picture]"
    )
    return ";".join(graph)


async def _build_picture(settings: Settings, edits: list[Edit], joins: list[Join], work: Path) -> Path:
    destination = work / "picture.mp4"
    arguments = []
    for edit in edits:
        arguments.extend(("-threads", "2", "-i", str(edit.path)))
    for join in joins:
        if join.shared_frame_url:
            arguments.extend(("-i", str(resolve_media(settings, join.shared_frame_url))))
    await run_command(
        settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", "-filter_complex_threads", "2",
        *arguments, "-filter_complex", _picture_filter(edits, joins), "-map", "[picture]",
        "-frames:v", str(edits[-1].end), "-an", *ENCODER, str(destination), timeout=150,
    )
    return destination


async def _music_source(settings: Settings, project: Project) -> MusicSource | None:
    track_id = project.audio.bgm_track_id
    if not track_id or project.audio.bgm_volume <= 0:
        return None
    record = bgm_record(track_id, settings.coffee_audio_root)
    source = resolve_audio(record["file_path"], settings.coffee_audio_root) if record else None
    if source is None:
        return None
    _, length = stream_info(await probe(settings, source), "audio")
    start = project.audio.bgm_hook_start_sec
    if start is None:
        start = record["hook_start_sec"]
    if start >= length:
        raise MediaError(f"《{record['title']}》的高潮点超出音频总时长，请调低切入秒数。")
    if record.get("is_placeholder"):
        credit = f"本地生成占位配乐 · {record['title']} 槽位"
    else:
        credit = record.get("attribution") or f"{record['title']} by {record['artist']} · {record['license']}"
    return MusicSource(source, start, length - start, credit)


async def _prepare_music(settings: Settings, music: MusicSource, work: Path, duration: float) -> Path:
    sliced = work / "music-hook.wav"
    await run_command(
        settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", "-ss", f"{music.start:.8f}", "-i", str(music.path),
        "-t", f"{duration:.8f}", "-map", "0:a:0", "-vn", "-ar", str(SAMPLE_RATE), "-ac", "2",
        "-c:a", "pcm_f32le", str(sliced),
    )
    stream_info(await probe(settings, sliced), "audio")
    return sliced


def _audio_tempo(rate: float) -> str:
    if rate == 1:
        return ""
    filters = []
    while rate > 2:
        filters.append("atempo=2")
        rate /= 2
    while rate < .5:
        filters.append("atempo=0.5")
        rate *= 2
    filters.append(f"atempo={rate:.8f}")
    return "," + ",".join(filters)


def _native_audio(
    project: Project, edits: list[Edit], joins: list[Join], args: list[str], graph: list[str],
) -> int:
    input_index = 0
    tails = []
    for index, edit in enumerate(edits):
        duration = edit.frames / FPS
        edge = min(.012, duration / 2)
        if edit.audio_stream is not None and project.audio.asmr_volume > 0:
            args.extend(("-threads", "1", "-i", str(edit.path)))
            offset = round(edit.audio_offset * SAMPLE_RATE)
            raw = f"[{input_index}:{edit.audio_stream}]aresample={SAMPLE_RATE},asetpts=PTS-STARTPTS,{AUDIO_FORMAT}"
            if offset < 0:
                raw += f",atrim=start_sample={-offset},asetpts=PTS-STARTPTS"
            elif offset > 0:
                raw += f",adelay={offset}S:all=1"
            raw += _audio_tempo(edit.playback_rate)
            if project.audio.enable_transition_sfx and index < len(joins):
                bridge = joins[index].transition.audio_bridge
                tail = min(bridge.native_tail_sec, (edits[-1].end - edit.end) / FPS)
                if tail > 0:
                    graph.append(f"{raw},asplit=2[native_body{index}][native_tail{index}]")
                    raw = f"[native_body{index}]anull"
                    available = ((edit.audio_duration or edit.source_duration) + edit.audio_offset) / edit.playback_rate
                    # Use recorded audio beyond the cut when available. With no handle,
                    # carry the end of the outgoing atmosphere into the next shot.
                    tail_start = min(duration, max(0, available - tail))
                    delay = round(edit.end * SAMPLE_RATE / FPS)
                    ramp = min(.012, tail / 2)
                    label = f"[tail{index}]"
                    graph.append(
                        f"[native_tail{index}]atrim=start={tail_start:.8f},asetpts=PTS-STARTPTS,"
                        f"apad,atrim=duration={tail:.8f},afade=t=in:st=0:d={ramp:.8f},"
                        f"afade=t=out:st=0:d={tail:.8f},adelay={delay}S:all=1{label}"
                    )
                    tails.append(label)
            raw += ",apad"
            input_index += 1
        else:
            raw = f"anullsrc=r={SAMPLE_RATE}:cl=stereo"
        graph.append(
            f"{raw},atrim=duration={duration:.8f},asetpts=PTS-STARTPTS,{AUDIO_FORMAT},"
            f"afade=t=in:st=0:d={edge:.8f},afade=t=out:st={duration - edge:.8f}:d={edge:.8f}[native{index}]"
        )
    streams = "".join(f"[native{index}]" for index in range(len(edits)))
    native = f"{streams}concat=n={len(edits)}:v=0:a=1"
    if tails:
        graph.append(f"{native}[native_edit]")
        native = f"[native_edit]{''.join(tails)}amix=inputs={1 + len(tails)}:duration=first:normalize=0"
    graph.append(f"{native},volume={project.audio.asmr_volume:.6f}[asmr]")
    return input_index


def _add_cue(
    args: list[str], graph: list[str], root: Path, record: dict | None,
    index: int, output: str, start: float, length: float, gain: float,
) -> bool:
    if not record or length <= 0 or gain <= 0:
        return False
    source = resolve_audio(record["file_path"], root)
    if source is None:
        return False
    ramp = min(.012, length / 2)
    delay = max(0, round(start * SAMPLE_RATE))
    args.extend(("-i", str(source)))
    graph.append(
        f"[{index}:a:0]aresample={SAMPLE_RATE},{AUDIO_FORMAT},atrim=duration={length:.8f},"
        f"asetpts=PTS-STARTPTS,afade=t=in:st=0:d={ramp:.8f},"
        f"afade=t=out:st={length - ramp:.8f}:d={ramp:.8f},"
        f"volume={gain:.5f},adelay={delay}S:all=1{output}"
    )
    return True


def _audio_inputs(
    settings: Settings, project: Project, edits: list[Edit], joins: list[Join], music: Path | None,
) -> tuple[list[str], list[str]]:
    args: list[str] = []
    graph: list[str] = []
    source_index = _native_audio(project, edits, joins, args, graph)
    duration = edits[-1].end / FPS
    root = settings.coffee_audio_root
    layers = ["[asmr]"]

    if music:
        args.extend(("-stream_loop", "-1", "-i", str(music)))
        graph.append(
            f"[{source_index}:a:0]aresample={SAMPLE_RATE},{AUDIO_FORMAT},asetpts=N/SR/TB,"
            f"atrim=duration={duration:.8f},volume={project.audio.bgm_volume:.6f},"
            f"afade=t=in:st=0:d=0.6,afade=t=out:st={duration - 1.5:.8f}:d=1.5[music]"
        )
        source_index += 1
        layers.append("[music]")

    shot_cues = [
        sfx_record(edit.shot.sfx_id, root) if edit.shot.sfx_id else None
        for edit in edits
    ]
    shot_effects = []
    for index, (edit, record) in enumerate(zip(edits, shot_cues, strict=True)):
        if not record or record.get("category") == "transition":
            continue
        label = f"[shot_fx{index}]"
        if _add_cue(args, graph, root, record, source_index, label, edit.start / FPS, edit.frames / FPS,
                    record["default_gain"] * project.audio.asmr_volume):
            shot_effects.append(label)
            source_index += 1

    transition_effects = []
    if project.audio.enable_transition_sfx:
        for index, join in enumerate(joins):
            cue = join.transition.audio_bridge
            override = shot_cues[index]
            cues = []
            if override and override.get("category") == "transition":
                lead = -override["j_cut_lead_sec"]
                cues.append((override, lead, max(.45, -lead + .25), override["default_gain"]))
            elif cue.type != "none":
                identifier = cue.sfx_id or PREVIOUS_SFX_IDS.get(cue.sfx_file or "")
                record = sfx_record(identifier, root) if identifier else sfx_file_record(cue.sfx_file, root)
                if record:
                    cues.append((record, cue.lead_sec, cue.duration_sec, record["default_gain"] * 10 ** (cue.gain_db / 20)))
            for layer in cue.additional_cues:
                if any(record["id"] == layer.sfx_id for record, *_ in cues):
                    continue
                record = sfx_record(layer.sfx_id, root) or sfx_file_record(layer.sfx_file, root)
                if record:
                    cues.append((record, layer.lead_sec, layer.duration_sec, layer.gain))
            for layer_index, (record, lead, length, gain) in enumerate(cues):
                start = max(0, join.boundary / FPS + lead)
                label = f"[bridge{index}_{layer_index}]"
                if _add_cue(args, graph, root, record, source_index, label, start, min(length, duration - start), gain):
                    transition_effects.append(label)
                    source_index += 1

    # Availability determines which of the four audio sources feed the bus. The
    # native stem is always present and fixes the schedule even for a silent edit.
    for labels, output in ((shot_effects, "[shot_effects]"), (transition_effects, "[transition_effects]")):
        if len(labels) > 1:
            graph.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0{output}")
            layers.append(output)
        else:
            layers.extend(labels)
    if len(layers) > 1:
        graph.append(f"{''.join(layers)}amix=inputs={len(layers)}:duration=first:normalize=0[mixed]")
    else:
        graph.append("[asmr]anull[mixed]")
    graph.append(f"[mixed]atrim=duration={duration:.8f}[sound]")
    return args, graph


async def _normalize_loudness(settings: Settings, mixed: Path, work: Path, duration: float) -> Path:
    destination = work / "sound.m4a"
    stats = work / "loudness.json"
    filters = await run_command(settings.ffmpeg_bin, "-hide_banner", "-h", "filter=loudnorm", timeout=10)
    measured_filter = LOUDNESS
    if b"stats_file" in filters:
        await run_command(
            settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-i", str(mixed), "-af",
            f"{LOUDNESS}:print_format=json:stats_file={stats.name}", "-f", "null", "-", timeout=45, cwd=work,
        )
        stats_data = json.loads(stats.read_text(encoding="utf-8"))
        names = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
        measured = [float(stats_data[key]) for key in names]
        if all(math.isfinite(value) for value in measured) and -99 <= measured[0] <= 0:
            options = ("measured_I", "measured_TP", "measured_LRA", "measured_thresh", "offset")
            measured_filter += ":linear=true:" + ":".join(
                f"{key}={value:.4f}" for key, value in zip(options, measured, strict=True)
            )
    await run_command(
        settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", "-i", str(mixed), "-af",
        f"{measured_filter},aresample={SAMPLE_RATE},apad,atrim=duration={duration:.8f}",
        "-t", f"{duration:.8f}", "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), str(destination), timeout=45,
    )
    return destination


async def _build_sound(
    settings: Settings, project: Project, edits: list[Edit], joins: list[Join], music: Path | None, work: Path,
) -> Path:
    duration = edits[-1].end / FPS
    args, graph = _audio_inputs(settings, project, edits, joins, music)
    mixed = work / "mix.wav"
    await run_command(
        settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", "-filter_complex_threads", "2",
        *args, "-filter_complex", ";".join(graph), "-map", "[sound]", "-t", f"{duration:.8f}",
        "-c:a", "pcm_f32le", str(mixed), timeout=90,
    )
    return await _normalize_loudness(settings, mixed, work, duration)


def _render_end_card(settings: Settings, project: Project, work: Path, *, lakeside_sky: bool = False) -> Path | None:
    if not project.audio.show_end_card:
        return None
    font = settings.coffee_fonts_root / "NotoSerifSC.ttf"
    if not font.is_file():
        raise MediaError("找不到 Noto Serif SC 字体，请核对 COFFEE_FONTS_ROOT。")
    image = Image.new("RGBA", (1080, 1920 - END_CARD_TOP))
    draw = ImageDraw.Draw(image)
    if lakeside_sky:
        entries = ((project.product_name, 116, 44, 255, 0),)
    elif project.style == "nature_morph":
        entries = ((project.product_name, 52, 28, 242, 1),)
    else:
        subtext = project.audio.end_card_subtext
        if subtext is None:
            subtext = project.promo_cta
        entries = (
            (project.product_name, 64, 19, 255, 1),
            (subtext, 33, 101, 217, 2),
        )
    for value, font_size, top, opacity, outline in entries:
        text = " ".join(value.split())
        if not text:
            continue
        try:
            face = ImageFont.truetype(str(font), font_size)
            max_width = 886 - 2 * outline
            if (width := face.getlength(text)) > max_width:
                face = face.font_variant(size=max(1, math.floor(font_size * max_width / width)))
        except OSError as error:
            raise MediaError("无法加载 Noto Serif SC 字体，请检查字体文件。") from error
        if lakeside_sky:
            draw.text((540, top), text, font=face, anchor="mt", fill=(14, 60, 48, opacity))
            continue
        draw.text((97, top + 3), text, font=face, anchor="lt", fill=(34, 25, 20, round(0.74 * opacity)))
        draw.text(
            (97, top), text, font=face, anchor="lt", fill=(250, 247, 242, opacity),
            stroke_width=outline, stroke_fill=(34, 25, 20, round(0.78 * opacity)),
        )
    if image.getbbox() is None:
        return None
    path = work / "end-card.png"
    image.save(path)
    return path


async def _package(
    settings: Settings, project: Project, edits: list[Edit], picture: Path, sound: Path, work: Path,
) -> Path:
    output = work / "final.mp4"
    final = edits[-1]
    duration = final.end / FPS
    lakeside_sky = final.source == "mock" and any(
        edit.shot.role == "scene" and edit.revision.first_frame_ref == SALT_LAKE_SHORE for edit in edits
    )
    card = _render_end_card(settings, project, work, lakeside_sky=lakeside_sky) if final.shot.role == "cta" else None
    if card:
        card_duration = NATURE_END_CARD_SECONDS if project.style == "nature_morph" else END_CARD_SECONDS
        start = max(final.start / FPS, duration - card_duration)
        graph = (
            f"[2:v]format=rgba,fade=t=in:st=0:d={END_CARD_FADE_SECONDS}:alpha=1,"
            f"trim=duration={END_CARD_FADE_SECONDS + 2 / FPS:.8f},setpts=PTS-STARTPTS+{start:.8f}/TB[card];"
            f"[0:v][card]overlay=y={162 if lakeside_sky else END_CARD_TOP}:enable='gte(t,{start:.8f})'[picture]"
        )
        video = (
            "-loop", "1", "-framerate", str(FPS), "-i", str(card),
            "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[picture]", *ENCODER,
        )
    else:
        video = ("-map", "0:v:0", "-c:v", "copy")
    await run_command(
        settings.ffmpeg_bin, "-hide_banner", "-v", "error", "-y", "-threads", "2",
        "-i", str(picture), "-i", str(sound), *video, "-map", "1:a:0", "-c:a", "copy", "-movflags", "+faststart",
        "-t", f"{duration:.8f}", str(output), timeout=150,
    )
    return output


def social_copy(project: Project) -> SocialCopy:
    featured = project.product_name
    points = "，".join(point.strip().rstrip("。") for point in project.selling_points[:3] if point.strip())
    offer = project.promo_cta.strip().rstrip("。")
    titles = [
        f"今天在咖啡店喝到一杯{featured}",
        f"把课间留给{featured}",
        f"{featured}｜{offer or '到店试试这杯新品'}",
    ]
    body = "。".join(part for part in (f"来店试试这杯{featured}", points, offer or "约朋友一起来尝鲜") if part) + "。"
    product_tag = "#" + "".join(char for char in featured if char.isalnum())[:18]
    tags = ["#校园咖啡", "#小店探访", "#新品打卡"]
    if product_tag != "#":
        tags.insert(1, product_tag)
    return SocialCopy(titles=titles, body=body, tags=list(dict.fromkeys(tags)))


async def compose(
    settings: Settings, project: Project, job_id: str, progress: Progress,
) -> ExportJob:
    await progress("align", 12, "检查已选版本、裁剪分镜、应用转场")
    track = await _music_source(settings, project)
    edits, joins = await _edits(settings, project, track)
    directory = settings.coffee_storage_root / "exports"
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{project.project_id}_{job_id}.mp4"
    with TemporaryDirectory(prefix=f".render_{uuid4().hex}_", dir=directory) as temporary:
        work = Path(temporary)
        picture = await _build_picture(settings, edits, joins, work)
        await progress("music", 44, "截取轻音乐高潮段")
        music = await _prepare_music(settings, track, work, edits[-1].end / FPS) if track else None
        await progress("mix", 67, "混音咖啡原声与转场声桥")
        sound = await _build_sound(settings, project, edits, joins, music, work)
        await progress("pack", 82, "封装 1080×1920 成片")
        final = await _package(settings, project, edits, picture, sound, work)
        metadata = await probe(settings, final)
        video, actual = stream_info(metadata, "video")
        audio, sound_duration = stream_info(metadata, "audio")
        if (
            video.get("width") != 1080 or video.get("height") != 1920
            or video.get("avg_frame_rate") != "30/1"
            or video.get("codec_name") != "h264" or audio.get("codec_name") != "aac"
            or abs(actual - edits[-1].end / FPS) > 1e-4
            or abs(sound_duration - actual) > 1024 / SAMPLE_RATE
        ):
            raise MediaError("输出媒体未通过分辨率、帧率、编码或时长校验，请重新导出。")
        final.replace(directory / name)
    return ExportJob(
        job_id=job_id,
        status="ready",
        stage="ready",
        progress=100,
        message="成片可以下载了。",
        video_url=public_url("exports", name),
        duration_sec=round(actual, 3),
        sources=list(dict.fromkeys(edit.source for edit in edits)),
        social_copy=social_copy(project),
        music_credit=track.credit if track else None,
    )
