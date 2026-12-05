"""Prepare, execute and receive a versioned shoot on the same application process."""

import asyncio
import logging
import math
import re
import shutil
from collections.abc import Callable
from contextlib import suppress
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from dotenv import dotenv_values
from watchdog.events import FileSystemEvent, FileSystemEventHandler, FileSystemMovedEvent
from watchdog.observers import Observer

from app.config import Settings
from app.media import MediaError, probe, public_url, resolve_media, run_command, stream_info
from app.pipeline.s1_keyframe_qc import inspect_keyframes
from app.pipeline.s1_keyframe_workflow import keyframe_signature
from app.pipeline.s2_director import take_frame_plan
from app.pipeline.s3_prompt_compiler import is_salt_lake, sanitize_veo_prompt
from app.runners.salt_lake_renderer import render_salt_lake
from app.schemas import GenerateResult, Project, RunnerMode, ShootPackage, Shot, ShotRevision
from app.store import ProjectNotFound, ProjectStore

logger = logging.getLogger(__name__)
MAX_CLIP_BYTES = 200 * 1024 * 1024
TARGET_NAME = re.compile(r"(?P<project>proj_[a-f0-9]{32})_(?P<shot>[A-Za-z0-9_-]{1,90})_v(?P<version>[1-9][0-9]*)\.mp4")
MODES: dict[str, RunnerMode] = {
    "flow_bridge": "flow_bridge", "flow_playwright": "flow_playwright", "mock": "mock",
}


class StaleShoot(MediaError):
    def __init__(self, message: str = "这条拍摄任务已被更新，请刷新镜头后重试。") -> None:
        super().__init__(message)


class AlreadyIngested(Exception):
    def __init__(self, shot: Shot) -> None:
        self.shot = shot


class InboxEvents(FileSystemEventHandler):
    def __init__(self, notify: Callable[[Path], None]):
        self.notify = notify

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.notify(Path(str(event.src_path)))

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.notify(Path(str(event.src_path)))

    def on_moved(self, event: FileSystemMovedEvent) -> None:
        if not event.is_directory:
            self.notify(Path(str(event.dest_path)))


def _default_mode(settings: Settings) -> RunnerMode:
    configured = environ.get("FLOW_RUNNER_MODE")
    if configured in MODES:
        return MODES[configured]
    for env_file in reversed(settings.model_config.get("env_file") or ()):
        path = Path(env_file)
        if path.is_file():
            try:
                value = dotenv_values(path).get("FLOW_RUNNER_MODE")
            except OSError:
                continue
            if value in MODES:
                return MODES[value]
    return settings.flow_runner_mode


def _next_revision(shot: Shot) -> int:
    return 1 + max((entry.revision for entry in shot.revision_history), default=0)


def _target(project_id: str, shot_id: str, revision: int) -> str:
    return f"{project_id}_{shot_id}_v{revision}.mp4"


def _package(project: Project, shot: Shot, provider: RunnerMode, skills_root: Path) -> ShootPackage:
    prompt = sanitize_veo_prompt(project, shot.compiled_veo_prompt, shot)
    if not prompt:
        raise MediaError("请先完成分镜和拍摄提示词。")
    requires_frames = project.style == "nature_morph" or provider != "mock"
    if requires_frames and not shot.first_frame_ref:
        raise MediaError("请先上传并绑定首帧参考图。")
    if project.style == "nature_morph" and shot.role == "cta":
        if shot.keyframe_track != "track_a_pixel_lock" or not shot.outpaint_mask_url:
            raise MediaError("第 4 镜需要先准备 Track A 原杯像素锁定画面。")
    mode, end_frame = take_frame_plan(
        project, shot, local_salt_lake=provider == "mock" and is_salt_lake(project, skills_root),
    )
    if mode == "first_last_frame" and not (shot.first_frame_ref and end_frame):
        if requires_frames:
            raise MediaError("这个镜头需要绑定首帧和末帧。")
        mode = "image_to_video"
    revision = _next_revision(shot)
    return ShootPackage(
        project_id=project.project_id,
        shot_id=shot.shot_id,
        revision=revision,
        generation_mode=mode,
        reference_asset_id=shot.reference_asset_id,
        end_reference_asset_id=shot.end_reference_asset_id,
        first_frame_url=shot.first_frame_ref,
        last_frame_url=end_frame if mode == "first_last_frame" else None,
        compiled_veo_prompt=prompt,
        recommended_clip_sec=4 if shot.duration_sec <= 4 else 6,
        target_filename=_target(project.project_id, shot.shot_id, revision),
        provider=provider,
        camera_angle=shot.keyframe_camera_angle or shot.camera_angle,
        camera_movement=shot.camera_movement,
        director_intent=shot.director_intent,
        diagnosis=shot.diagnosis,
    )


def _same_request(active: ShootPackage | None, expected: ShootPackage) -> bool:
    return (
        active is not None and active.revision == expected.revision and active.requested_at == expected.requested_at
    )


def _fingerprint(path: Path) -> tuple[int, int, int, int] | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        result = path.stat()
        return result.st_dev, result.st_ino, result.st_size, result.st_mtime_ns
    except OSError:
        return None


async def _wait_for_complete_file(path: Path) -> tuple[int, int, int, int] | None:
    previous = None
    stable = 0
    for _ in range(24):
        current = await asyncio.to_thread(_fingerprint, path)
        if current is None:
            return None
        if previous == current and current[2] > 0:
            stable += 1
            if stable == 2:
                return current
        else:
            stable = 0
        previous = current
        await asyncio.sleep(0.4)
    return None


def _display_aspect(stream: dict) -> float:
    try:
        width, height = int(stream["width"]), int(stream["height"])
        width_ratio, height_ratio = (stream.get("sample_aspect_ratio") or "1:1").split(":")
        sample_aspect = float(width_ratio) / float(height_ratio) if width_ratio != "0" else 1.0
        rotation = next(
            (item.get("rotation") for item in stream.get("side_data_list", []) if "rotation" in item),
            stream.get("tags", {}).get("rotate", 0),
        )
        ratio = width * sample_aspect / height
        return ratio if round(float(rotation) / 90) % 2 == 0 else 1 / ratio
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        raise MediaError("无法读取视频的有效画幅。") from error


async def _validate_clip(settings: Settings, file: Path) -> float:
    metadata = await probe(settings, file)
    container = metadata.get("format", {})
    brand = str(container.get("tags", {}).get("major_brand", "")).strip().lower()
    if "mp4" not in str(container.get("format_name", "")).split(",") or brand == "qt":
        raise MediaError("请选择 Google Flow 下载的 MP4 片段。")
    stream, duration = stream_info(metadata, "video")
    if not math.isclose(_display_aspect(stream), 9 / 16, rel_tol=0.025):
        raise MediaError("请导入 9:16 竖屏剪辑。")
    await run_command(
        settings.ffmpeg_bin, "-nostdin", "-v", "error", "-xerror", "-i", str(file),
        "-map", f"0:{stream['index']}", "-frames:v", "1", "-f", "null", "-", timeout=25,
    )
    return max(0.001, round(duration, 3))


class GoogleFlowRunner:
    def __init__(self, settings: Settings, store: ProjectStore) -> None:
        self.settings = settings
        self.store = store
        self.inbox = settings.coffee_storage_root / "flow_inbox"
        self.shots = settings.coffee_storage_root / "shots"
        self.shoot_slots = asyncio.Semaphore(settings.flow_max_parallel)
        self.browser_lock = asyncio.Lock()
        self.job_tasks: dict[tuple[str, str], asyncio.Task[None]] = {}
        self.inbox_tasks: dict[Path, asyncio.Task[None]] = {}
        self.observer = None

    async def start(self) -> None:
        if self.observer is not None:
            return
        loop = asyncio.get_running_loop()
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.shots.mkdir(parents=True, exist_ok=True)
        watched = {self.inbox}
        if self.settings.flow_download_dir and self.settings.flow_download_dir.is_dir():
            watched.add(self.settings.flow_download_dir)
        observer = Observer()
        handler = InboxEvents(lambda path: loop.call_soon_threadsafe(self._queue_inbox, path))
        for folder in watched:
            observer.schedule(handler, str(folder), recursive=False)
        observer.start()
        self.observer = observer
        for project_id in self.store.project_ids():
            try:
                project = self.store.get(project_id)
            except (ProjectNotFound, OSError, ValueError):
                logger.warning("Flow recovery skipped an unreadable project: %s", project_id)
                continue
            for shot in project.shots:
                package = shot.pending_shoot
                if package is None:
                    continue
                if package.provider == "flow_playwright":
                    final = self.inbox / package.target_filename
                    if not final.is_file():
                        await self._fallback(
                            package, "上次自动拍摄可能已提交，请先查看原 Flow 任务并回传对应片段。",
                        )
                elif package.provider == "mock":
                    self._queue_shoot(package)
        for folder in watched:
            for existing in folder.glob("*.mp4"):
                self._queue_inbox(existing)

    async def close(self) -> None:
        if self.observer is not None:
            self.observer.stop()
            await asyncio.to_thread(self.observer.join)
            self.observer = None
        tasks = [*self.job_tasks.values(), *self.inbox_tasks.values()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.job_tasks.clear()
        self.inbox_tasks.clear()

    async def generate(
        self, project_id: str, shot_id: str, mode: RunnerMode | None = None,
    ) -> GenerateResult:
        state = self.store.get(project_id)
        provider = mode or state.runner_mode or _default_mode(self.settings)
        initial = state.shot(shot_id)
        requires_frames = state.style == "nature_morph" or provider != "mock"
        qc = None
        if requires_frames and initial.pending_shoot is None:
            qc = await asyncio.to_thread(inspect_keyframes, self.settings, state)
            if not qc.ready:
                raise StaleShoot("请先准备四镜首帧，回传缺失图片并修复阻断项，再送拍。")

        def reserve(project: Project) -> tuple[ShootPackage, bool]:
            shot = project.shot(shot_id)
            if shot.pending_shoot is not None:
                return shot.pending_shoot, False
            if requires_frames:
                if qc is None or keyframe_signature(project) != keyframe_signature(state):
                    raise StaleShoot("首帧刚刚有调整，请再检查一次后送拍。")
                project.keyframe_qc = qc
            package = _package(project, shot, provider, self.settings.coffee_skills_root)
            if requires_frames:
                references = [package.first_frame_url, package.last_frame_url]
                for reference in (item for item in references if item):
                    if resolve_media(self.settings, reference).suffix.lower() not in {".jpg", ".png"}:
                        raise MediaError("请选择工作室归一化的 JPG 或 PNG 首帧。")
            shot.pending_shoot = package
            shot.status, shot.progress, shot.error = "generating", 0, None
            return package, True

        project, (package, created) = await self.store.edit(project_id, reserve)
        shot = project.shot(shot_id)
        if created:
            self.store.publish(
                project_id, "shot_progress", shot_id=shot_id, status=shot.status, progress=0,
                stage=package.provider, message="已准备拍摄任务",
            )
        if package.provider == "flow_bridge":
            self._publish_bridge(package)
        elif created:
            self._queue_shoot(package)
        return GenerateResult(runner_mode=package.provider, shot=shot, shoot_package=package)

    def _publish_bridge(self, package: ShootPackage, reason: str | None = None) -> None:
        self.store.publish(
            package.project_id, "flow_bridge_ready", shot_id=package.shot_id,
            package=package.model_dump(mode="json"), reason=reason,
        )

    def _queue_shoot(self, package: ShootPackage) -> None:
        key = package.project_id, package.shot_id
        current = self.job_tasks.get(key)
        if current and not current.done():
            return
        task = asyncio.create_task(self._process(package))
        self.job_tasks[key] = task
        task.add_done_callback(lambda done: self._forget(self.job_tasks, key, done))

    def _queue_inbox(self, path: Path) -> None:
        if self.observer is None or not TARGET_NAME.fullmatch(path.name):
            return
        current = self.inbox_tasks.get(path)
        if current and not current.done():
            return
        task = asyncio.create_task(self._receive(path))
        self.inbox_tasks[path] = task
        task.add_done_callback(lambda done: self._forget(self.inbox_tasks, path, done))

    @staticmethod
    def _forget(tasks: dict, key: object, done: asyncio.Task[None]) -> None:
        if tasks.get(key) is done:
            del tasks[key]
        if not done.cancelled() and (error := done.exception()):
            logger.error("Flow background task failed", exc_info=(type(error), error, error.__traceback__))

    async def _receive(self, path: Path) -> None:
        match = TARGET_NAME.fullmatch(path.name)
        if match is None:
            return
        project_id, shot_id = match["project"], match["shot"]
        try:
            package = self.store.get(project_id).shot(shot_id).pending_shoot
        except (ProjectNotFound, KeyError):
            return
        if package is None or package.target_filename != path.name or package.provider == "mock":
            return
        ready = await _wait_for_complete_file(path)
        if ready is None:
            return
        try:
            await self._ingest(project_id, shot_id, path, package, ready)
        except (StaleShoot, FileNotFoundError):
            return
        except (MediaError, OSError) as error:
            self.store.publish(
                project_id, "shot_ingest_error", shot_id=shot_id, stage="flow",
                message=str(error) if isinstance(error, MediaError) else "无法读取回传文件。",
            )
            logger.warning("Flow inbox file rejected: %s", path.name)

    async def ingest(self, project_id: str, shot_id: str, file: Path) -> Shot:
        project = self.store.get(project_id)
        pending = project.shot(shot_id).pending_shoot
        return await self._ingest(project_id, shot_id, file, pending, source_override="flow_bridge")

    async def _ingest(
        self,
        project_id: str,
        shot_id: str,
        file: Path,
        expected: ShootPackage | None,
        fingerprint: tuple[int, int, int, int] | None = None,
        *,
        source_override: RunnerMode | None = None,
        render_effect: Literal["salt_lake_morph"] | None = None,
    ) -> Shot:
        identity = await asyncio.to_thread(_fingerprint, file)
        if file.suffix.lower() != ".mp4" or identity is None or not identity[2]:
            raise MediaError("请选择有效的 MP4 文件。")
        if identity[2] > MAX_CLIP_BYTES:
            raise MediaError("单个 MP4 不能超过 200 MB。")
        if fingerprint is not None and identity != fingerprint:
            raise StaleShoot()
        self.shots.mkdir(parents=True, exist_ok=True)
        temporary = self.shots / f".ingest-{uuid4().hex}.mp4"
        promoted = None
        try:
            await asyncio.to_thread(shutil.copyfile, file, temporary)
            if await asyncio.to_thread(_fingerprint, file) != identity:
                raise StaleShoot()
            duration = await _validate_clip(self.settings, temporary)

            def commit(project: Project) -> Shot:
                nonlocal promoted
                shot = project.shot(shot_id)
                if expected is not None and not _same_request(shot.pending_shoot, expected):
                    if source_override is None and any(
                        item.revision == expected.revision for item in shot.revision_history
                    ):
                        raise AlreadyIngested(shot)
                    raise StaleShoot()
                if expected is None and shot.pending_shoot is not None:
                    raise StaleShoot()

                direct_provider = (source_override or "mock") if project.style == "nature_morph" else "mock"
                package = shot.pending_shoot or _package(project, shot, direct_provider, self.settings.coffee_skills_root)
                revision_provider = source_override or package.provider
                mode, end_frame = package.generation_mode, package.last_frame_url
                if (source_override == "flow_bridge" and package.provider == "mock" and shot.role == "hook"
                        and is_salt_lake(project, self.settings.coffee_skills_root)):
                    # A manual Flow upload that arrives during local rendering used the Flow frame plan.
                    mode, end_frame = take_frame_plan(project, shot, local_salt_lake=False)
                final_name = package.target_filename
                version = ShotRevision(
                    revision=package.revision,
                    provider=revision_provider,
                    render_effect=render_effect,
                    video_url=public_url("shots", final_name),
                    actual_duration_sec=duration,
                    compiled_veo_prompt=package.compiled_veo_prompt,
                    camera_angle=package.camera_angle,
                    camera_movement=package.camera_movement,
                    director_intent=package.director_intent,
                    diagnosis=package.diagnosis,
                    reference_asset_id=package.reference_asset_id,
                    end_reference_asset_id=package.end_reference_asset_id,
                    first_frame_ref=package.first_frame_url,
                    last_frame_ref=end_frame,
                    generation_mode=mode,
                )
                temporary.replace(self.shots / final_name)
                promoted = self.shots / final_name
                shot.revision_history.append(version)
                shot.active_revision = version.revision
                shot.video_url = version.video_url
                shot.actual_duration_sec = version.actual_duration_sec
                shot.pending_shoot = None
                shot.status, shot.progress, shot.error = "ready", 100, None
                return shot

            try:
                _, result = await self.store.edit(project_id, commit)
            except AlreadyIngested as duplicate:
                return duplicate.shot
            except BaseException:
                if promoted:
                    promoted.unlink(missing_ok=True)
                raise
        finally:
            temporary.unlink(missing_ok=True)

        self.store.publish(
            project_id, "shot_ready", shot_id=shot_id, status=result.status, progress=100,
            revision=result.active_revision, shot=result.model_dump(mode="json"),
        )
        return result

    async def _progress(self, package: ShootPackage, percent: int, message: str) -> None:
        def update(project: Project) -> int:
            shot = project.shot(package.shot_id)
            if not _same_request(shot.pending_shoot, package):
                raise StaleShoot()
            shot.progress = max(shot.progress, min(99, max(0, percent)))
            return shot.progress

        _, current_progress = await self.store.edit(package.project_id, update)
        self.store.publish(
            package.project_id, "shot_progress", shot_id=package.shot_id, status="generating",
            progress=current_progress, stage=package.provider, message=message,
        )

    async def _mock(self, package: ShootPackage) -> None:
        project = self.store.get(package.project_id)
        if is_salt_lake(project, self.settings.coffee_skills_root):
            await self._progress(package, 18, "读取商品和盐湖关键帧")
            with TemporaryDirectory(prefix="salt-lake-") as work:
                file = Path(work) / "take.mp4"
                await self._progress(package, 38, "渲染杯中盐湖运镜")
                await render_salt_lake(self.settings, project, package, file)
                await self._progress(package, 93, "校验本地镜头")
                await self._ingest(package.project_id, package.shot_id, file, package, render_effect="salt_lake_morph")
            return
        order = project.shot(package.shot_id).order
        clip = (order + package.revision - 2) % 4 + 1
        for percent, message in (
            (18, "准备咖啡样片"), (46, "排练镜头动作"), (76, "检查竖屏构图"), (94, "校验样片时长"),
        ):
            await asyncio.sleep(0.18)
            await self._progress(package, percent, message)
        file = resolve_media(self.settings, f"/demo/clips/shot_{clip}.mp4")
        await self._ingest(package.project_id, package.shot_id, file, package)

    async def _process(self, package: ShootPackage) -> None:
        try:
            if package.provider == "mock":
                async with self.shoot_slots:
                    await self._mock(package)
                return
            async with self.browser_lock:
                await self._progress(package, 4, "准备打开 Google Flow")
                file = await self._automate(package)
                if file is None:
                    return
                await self._ingest(package.project_id, package.shot_id, file, package)
        except StaleShoot:
            return
        except (MediaError, OSError, KeyError) as error:
            reason = str(error) if isinstance(error, MediaError) else "无法读取镜头，请重试。"
            if package.provider == "flow_playwright":
                await self._fallback(package, reason)
            else:
                await self._fail(package, reason)

    async def _automate(self, package: ShootPackage) -> Path | None:
        from .flow_playwright import FlowAutomationError, run_playwright

        async def on_progress(percent: int, message: str) -> None:
            await self._progress(package, percent, message)

        try:
            return await run_playwright(self.settings, package, self.inbox, on_progress)
        except FlowAutomationError as error:
            reason = "请先查看 Flow 原任务，再回传对应片段。" if error.submitted else str(error)
            await self._fallback(package, reason)
            return None

    async def _fallback(self, package: ShootPackage, reason: str) -> None:
        def change(project: Project) -> ShootPackage:
            shot = project.shot(package.shot_id)
            if not _same_request(shot.pending_shoot, package):
                raise StaleShoot()
            replacement = package.model_copy(update={"provider": "flow_bridge"})
            shot.pending_shoot = replacement
            return replacement

        with suppress(StaleShoot):
            _, replacement = await self.store.edit(package.project_id, change)
            self._publish_bridge(replacement, reason)

    async def _fail(self, package: ShootPackage, reason: str) -> None:
        def change(project: Project) -> None:
            shot = project.shot(package.shot_id)
            if not _same_request(shot.pending_shoot, package):
                raise StaleShoot()
            shot.pending_shoot = None
            shot.status, shot.progress, shot.error = "error", 0, reason

        with suppress(StaleShoot):
            await self.store.edit(package.project_id, change)
            self.store.publish(
                package.project_id, "shot_failed", shot_id=package.shot_id, stage=package.provider,
                status="error", progress=0, message=reason,
            )
