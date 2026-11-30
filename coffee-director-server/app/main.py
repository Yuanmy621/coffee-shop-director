"""Single FastAPI gateway for the complete coffee promo workflow."""

import asyncio
import logging
import re
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema
from sse_starlette import EventSourceResponse, JSONServerSentEvent

from .audio_catalog import audio_catalog, resolve_audio
from .config import Settings
from .media import PUBLIC_FOLDERS, MediaError, resolve_media
from .pipeline.s1_normalizer import MAX_UPLOAD_BYTES, normalize_asset
from .pipeline.s2_director import plan_storyboard, rebuild_transitions, update_beat_recommendations
from .pipeline.s3_prompt_compiler import compile_shot
from .pipeline.s4_diagnosis import activate_revision, diagnose_shot
from .pipeline.s5_composer import compose
from .runners.google_flow_runner import MAX_CLIP_BYTES, GoogleFlowRunner, StaleShoot
from .schemas import (
    Asset,
    AssetNormalizationResult,
    AudioCatalogResult,
    DiagnosisRequest,
    ExportJob,
    GenerateRequest,
    GenerateResult,
    Key,
    Note,
    Project,
    ProjectCreate,
    ShootPackage,
    Shot,
    ShotPatch,
    StoryboardResult,
)
from .store import ProjectNotFound, ProjectStore
from .studio_sync import MOVEMENT_PRESETS, StudioSync, apply_sync

logger = logging.getLogger(__name__)


class AssetTagPatch(BaseModel):
    cup_geometry: Note | None = None
    liquid_visual: Note | None = None


def studio_schema() -> dict:
    _, schema = models_json_schema(
        [(model, "validation") for model in (
            Project, ProjectCreate, Asset, AssetNormalizationResult, StoryboardResult, Shot, ShotPatch,
            ShootPackage, GenerateResult, ExportJob, StudioSync, AudioCatalogResult,
        )],
        title="Coffee Shop Director project API",
    )
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}


def find_job(project: Project, job_id: str) -> ExportJob:
    job = next((item for item in project.export_jobs if item.job_id == job_id), None)
    if job is None:
        raise HTTPException(404, "找不到成片合成任务。")
    return job


def _replace_shot(project: Project, shot: Shot) -> None:
    project.shots = [shot if item.shot_id == shot.shot_id else item for item in project.shots]


def _recompile(project: Project, settings: Settings, ids: set[str]) -> None:
    project.shots = [
        compile_shot(project, shot, settings.coffee_skills_root) if shot.shot_id in ids else shot
        for shot in project.shots
    ]


def _edit_shot(project: Project, shot_id: str, patch: ShotPatch, settings: Settings) -> Shot:
    original = project.shot(shot_id)
    shot = original
    if patch.active_revision is not None and patch.active_revision != shot.active_revision:
        shot = activate_revision(shot, patch.active_revision)
    updates = patch.model_dump(exclude_unset=True, exclude={
        "order", "camera_preset", "instruction", "active_revision", "compiled_veo_prompt",
    })
    for key in ("reference_asset_id", "end_reference_asset_id"):
        if reference := updates.get(key):
            if reference not in {asset.asset_id for asset in project.assets}:
                raise ValueError("找不到该镜头的参考图。")
    updates = {
        key: value for key, value in updates.items()
        if value is not None or key in {"reference_asset_id", "end_reference_asset_id", "sfx_id", "transition_preset"}
    }
    if patch.camera_preset:
        updates["camera_movement"] = MOVEMENT_PRESETS.get(patch.camera_preset, patch.camera_preset)
    if instruction := (patch.instruction or "").strip():
        updates["merchant_notes"] = [*shot.merchant_notes, instruction][-12:]
        updates["director_intent"] = f"{shot.director_intent[:750]}\n{instruction}".strip()
    if updates:
        shot = shot.model_copy(update=updates)
    _replace_shot(project, shot)

    affecting_frames = patch.order is not None or bool(
        {"reference_asset_id", "end_reference_asset_id", "transition_preset"} & updates.keys()
    )
    ids = {shot_id} if set(updates) - {"director_intent", "sfx_id"} else set()
    if affecting_frames:
        before = {item.shot_id: item.prompt_continuity() for item in project.shots}
        ordered = sorted(project.shots, key=lambda item: item.order)
        if patch.order is not None:
            if patch.order > len(ordered):
                raise ValueError("镜头排序超出分镜范围。")
            ordered = [item for item in ordered if item.shot_id != shot_id]
            ordered.insert(patch.order - 1, shot)
            project.shots = [item.model_copy(update={"order": index})
                             for index, item in enumerate(ordered, 1)]
        rebuild_transitions(project, settings.coffee_skills_root)
        ids.update(item.shot_id for item in project.shots if before.get(item.shot_id) != item.prompt_continuity())
    if patch.duration_sec is not None or patch.order is not None:
        update_beat_recommendations(project, settings.coffee_audio_root)
    _recompile(project, settings, ids)
    updated = project.shot(shot_id)
    if patch.compiled_veo_prompt is not None:
        updated.compiled_veo_prompt = patch.compiled_veo_prompt
    return updated


async def _copy_upload(file: UploadFile, folder: Path) -> Path:
    if not file.filename or Path(file.filename).suffix.lower() != ".mp4":
        raise HTTPException(415, "请选择 MP4 视频。")
    if file.size is not None and file.size > MAX_CLIP_BYTES:
        raise HTTPException(413, "单个 MP4 不能超过 200 MB。")
    with NamedTemporaryFile(dir=folder, suffix=".mp4", prefix=".upload-", delete=False) as output:
        path = Path(output.name)
        total = 0
        try:
            while data := await file.read(1024 * 1024):
                total += len(data)
                if total > MAX_CLIP_BYTES:
                    raise HTTPException(413, "单个 MP4 不能超过 200 MB。")
                output.write(data)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return path


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    store = ProjectStore(settings.coffee_storage_root, settings.coffee_skills_root)
    runner = GoogleFlowRunner(settings, store)
    render_jobs: dict[str, asyncio.Task[ExportJob]] = {}
    render_slots = asyncio.Semaphore(1)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        def recover(project: Project) -> None:
            for job in project.export_jobs:
                if job.status in {"queued", "rendering"}:
                    job.status, job.stage, job.message = "failed", "failed", "服务已重启，请重新合成。"

        for project_id in store.project_ids():
            try:
                snapshot = store.get(project_id)
                if any(job.status in {"queued", "rendering"} for job in snapshot.export_jobs):
                    await store.edit(project_id, recover)
            except (OSError, ValueError, ProjectNotFound):
                continue
        await runner.start()
        try:
            yield
        finally:
            tasks = tuple(render_jobs.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await runner.close()

    app = FastAPI(title="Coffee Shop Director", version="1.0.0", lifespan=lifespan)
    app.state.settings, app.state.store, app.state.runner = settings, store, runner
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.allowed_origins,
        allow_credentials=False, allow_methods=["GET", "POST", "PATCH", "OPTIONS"], allow_headers=["*"],
    )

    @app.exception_handler(ProjectNotFound)
    async def missing_project(_request: Request, _error: ProjectNotFound):
        return JSONResponse(status_code=404, content={"detail": "找不到工作室项目。"})

    @app.exception_handler(KeyError)
    async def missing_shot(_request: Request, _error: KeyError):
        return JSONResponse(status_code=404, content={"detail": "找不到目标镜头或技能条目。"})

    @app.exception_handler(ValueError)
    async def invalid_operation(_request: Request, error: ValueError):
        return JSONResponse(status_code=409 if isinstance(error, StaleShoot) else 422, content={"detail": str(error)})

    @app.get("/api/health")
    async def health():
        return {"ready": True, "runner_mode": settings.flow_runner_mode, "watching": runner.observer is not None}

    @app.get("/api/studio/schema")
    async def schema():
        return studio_schema()

    @app.post("/api/projects", response_model=Project, status_code=201)
    async def create_project(body: ProjectCreate):
        return store.create(body)

    @app.get("/api/projects/{project_id}", response_model=Project)
    async def get_project(project_id: Key):
        return store.get(project_id)

    @app.post("/api/projects/{project_id}/studio/sync", response_model=Project)
    async def sync_project(project_id: Key, body: StudioSync):
        project, _ = await store.edit(project_id, lambda current: apply_sync(current, body, settings))
        return project

    @app.post("/api/projects/{project_id}/assets/normalize", response_model=AssetNormalizationResult)
    async def normalize(
        project_id: Key,
        file: Annotated[UploadFile | None, File()] = None,
        files: Annotated[list[UploadFile] | None, File()] = None,
        cup_geometry: Annotated[Note | None, Form()] = None,
        liquid_visual: Annotated[Note | None, Form()] = None,
    ):
        project = store.get(project_id)
        inputs = ([file] if file else []) + (files or [])
        if not inputs:
            raise HTTPException(422, "请选择需要整理的照片。")
        if len(inputs) > 40 - len(project.assets):
            raise HTTPException(422, "每个项目最多保留 40 张参考图。")
        assets = []
        store.publish(project_id, "normalization_progress", stage="normalization", progress=0)
        try:
            for index, image in enumerate(inputs, 1):
                data = await image.read(MAX_UPLOAD_BYTES + 1)
                if len(data) > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "每张照片最多 15 MB。")
                asset = await normalize_asset(
                    store.root, data, image.filename or "reference.jpg", cup_geometry=cup_geometry,
                    liquid_visual=liquid_visual, skills_root=settings.coffee_skills_root,
                )
                assets.append(asset)
                store.publish(project_id, "normalization_progress", stage="normalization",
                              progress=round(index * 90 / len(inputs)))
            def append(project: Project) -> None:
                if len(project.assets) + len(assets) > 40:
                    raise HTTPException(409, "本项目参考图数量已达上限。")
                project.assets.extend(assets)
            await store.edit(project_id, append)
        except BaseException:
            for asset in assets:
                for url in (asset.raw_url, asset.normalized_url, asset.alternate_normalized_url):
                    if url:
                        resolve_media(settings, url).unlink(missing_ok=True)
            store.publish(project_id, "normalization_failed", stage="normalization")
            raise
        store.publish(project_id, "assets_ready", progress=100, assets=[item.model_dump(mode="json") for item in assets])
        return AssetNormalizationResult(assets=assets)

    @app.patch("/api/projects/{project_id}/assets/{asset_id}", response_model=Asset)
    async def patch_asset(project_id: Key, asset_id: Key, body: AssetTagPatch):
        def edit(project: Project) -> Asset:
            asset = next((item for item in project.assets if item.asset_id == asset_id), None)
            if asset is None:
                raise HTTPException(404, "找不到参考图。")
            for key, text in body.model_dump(exclude_none=True).items():
                if text.strip():
                    setattr(asset, key, text.strip())
                    setattr(asset, f"{key}_confirmed", True)
            reference_frames = {asset.normalized_url, asset.alternate_normalized_url} - {None}
            _recompile(project, settings, {
                shot.shot_id for shot in project.shots
                if shot.reference_asset_id == asset_id or shot.first_frame_ref in reference_frames
            })
            return asset
        _, asset = await store.edit(project_id, edit)
        return asset

    @app.post("/api/projects/{project_id}/storyboard/plan", response_model=StoryboardResult)
    async def plan(project_id: Key):
        def create(project: Project) -> StoryboardResult:
            if any(shot.pending_shoot for shot in project.shots):
                raise HTTPException(409, "请先回传正在拍摄的镜头，再重新拆镜。")
            shots, transitions = plan_storyboard(project, settings.coffee_skills_root, settings.coffee_audio_root)
            if project.shots:
                ids = {shot.shot_id: f"{shot.shot_id}_{uuid4().hex[:8]}" for shot in shots}
                for shot in shots:
                    shot.shot_id = ids[shot.shot_id]
                for transition in transitions:
                    transition.from_shot_id = ids[transition.from_shot_id]
                    transition.to_shot_id = ids[transition.to_shot_id]
            project.shots, project.transitions = shots, transitions
            return StoryboardResult(shots=shots, transitions=transitions)
        _, result = await store.edit(project_id, create)
        store.publish(project_id, "storyboard_ready", storyboard=result.model_dump(mode="json"))
        return result

    @app.patch("/api/projects/{project_id}/shots/{shot_id}", response_model=Shot)
    async def patch_shot(project_id: Key, shot_id: Key, body: ShotPatch):
        _, shot = await store.edit(project_id, lambda project: _edit_shot(project, shot_id, body, settings))
        store.publish(project_id, "shot_updated", shot_id=shot_id, shot=shot.model_dump(mode="json"))
        return shot

    @app.post("/api/projects/{project_id}/shots/{shot_id}/diagnose", response_model=Shot)
    async def diagnose(project_id: Key, shot_id: Key, body: DiagnosisRequest):
        def edit(project: Project) -> Shot:
            if project.shot(shot_id).pending_shoot:
                raise HTTPException(409, "完成本镜回传后可以诊断重拍。")
            shot = diagnose_shot(project, shot_id, body.tag, settings.coffee_skills_root)
            _replace_shot(project, shot)
            return shot
        _, shot = await store.edit(project_id, edit)
        store.publish(project_id, "shot_diagnosed", shot_id=shot_id, shot=shot.model_dump(mode="json"))
        return shot

    @app.post("/api/projects/{project_id}/shots/{shot_id}/generate", response_model=GenerateResult)
    async def generate(project_id: Key, shot_id: Key, body: GenerateRequest | None = None):
        return await runner.generate(project_id, shot_id, body.runner_mode if body else None)

    @app.post("/api/projects/{project_id}/shots/{shot_id}/upload-clip", response_model=Shot)
    async def upload_clip(project_id: Key, shot_id: Key, file: Annotated[UploadFile, File()]):
        store.get(project_id).shot(shot_id)
        path = await _copy_upload(file, runner.inbox)
        try:
            return await runner.ingest(project_id, shot_id, path)
        finally:
            path.unlink(missing_ok=True)

    @app.get("/api/audio/catalog", response_model=AudioCatalogResult)
    async def get_audio_catalog():
        return audio_catalog(settings.coffee_audio_root)

    @app.get("/static/audio/{asset_path:path}")
    async def audio_preview(asset_path: str):
        path = resolve_audio(asset_path, settings.coffee_audio_root)
        if path is None:
            raise HTTPException(404, "该音频尚未安装。")
        return FileResponse(path)

    async def render_job(snapshot: Project, job: ExportJob) -> ExportJob:
        project_id, job_id = snapshot.project_id, job.job_id

        async def publish_result(kind: str, output: ExportJob) -> None:
            def edit(project: Project) -> None:
                project.export_jobs = [output if item.job_id == job_id else item for item in project.export_jobs]
            await store.edit(project_id, edit)
            store.publish(project_id, kind, job=output.model_dump(mode="json"))

        async def progress(stage: str, amount: int, message: str) -> None:
            job.stage, job.progress, job.message, job.status = stage, amount, message, "rendering"
            await publish_result("export_progress", job)

        async with render_slots:
            try:
                result = await compose(settings, snapshot, job_id, progress)
                await publish_result("export_ready", result)
                return result
            except (MediaError, OSError, ValueError) as error:
                job.stage, job.status, job.message = "failed", "failed", str(error)
                await publish_result("export_failed", job)
                return job
            except Exception:
                logger.exception("Unexpected render failure for job %s", job_id)
                job.stage, job.status, job.message = "failed", "failed", "合成中断，请重试。"
                await publish_result("export_failed", job)
                return job

    @app.post("/api/projects/{project_id}/export/render", response_model=ExportJob)
    async def render(project_id: Key, response: Response, wait: Annotated[bool, Query()] = True):
        job = ExportJob(job_id=uuid4().hex)

        def add(project: Project) -> None:
            if len(project.shots) != 4:
                raise HTTPException(422, "请先准备四个分镜。")
            previous = [item for item in project.export_jobs if item.status in {"queued", "rendering"}]
            if previous:
                raise HTTPException(409, "这个项目已有正在合成的成片。")
            project.export_jobs = [*project.export_jobs[-19:], job]

        snapshot, _ = await store.edit(project_id, add)
        task = asyncio.create_task(render_job(snapshot, job))
        render_jobs[job.job_id] = task
        task.add_done_callback(lambda done: render_jobs.pop(job.job_id, None))
        if wait:
            return await asyncio.shield(task)
        response.status_code = 202
        return job

    @app.get("/api/projects/{project_id}/export/{job_id}", response_model=ExportJob)
    async def export_status(project_id: Key, job_id: Key):
        return find_job(store.get(project_id), job_id)

    @app.get("/api/projects/{project_id}/stream")
    async def stream(project_id: Key):
        store.get(project_id)

        async def messages():
            async with store.listen(project_id) as events:
                def snapshot():
                    return {"type": "snapshot", "project_id": project_id,
                            "project": store.get(project_id).model_dump(mode="json")}
                yield JSONServerSentEvent(event="snapshot", data=snapshot())
                while True:
                    event = await events.get()
                    if event["type"] == "resync":
                        event = snapshot()
                    yield JSONServerSentEvent(
                        event=event["type"], data=event, id=str(event["id"]) if "id" in event else None,
                    )

        return EventSourceResponse(messages(), ping=15, headers={
            "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
        })

    def media_response(url: str, download: bool = False) -> FileResponse:
        try:
            path = resolve_media(settings, url)
        except MediaError as error:
            raise HTTPException(404, "没有找到对应的工作室文件。") from error
        return FileResponse(path, filename=path.name if download else None)

    @app.get("/storage/{folder}/{filename}", include_in_schema=False)
    async def storage(folder: str, filename: str, download: bool = False):
        if folder not in PUBLIC_FOLDERS:
            raise HTTPException(404)
        return media_response(f"/storage/{folder}/{filename}", download)

    @app.get("/storage/projects/{project_id}/{folder}/{filename}", include_in_schema=False)
    async def legacy_media(project_id: str, folder: str, filename: str):
        return media_response(f"/storage/projects/{project_id}/{folder}/{filename}")

    @app.get("/api/media/{folder}/{filename}", include_in_schema=False)
    async def previous_studio_media(folder: str, filename: str):
        return media_response(f"/api/media/{folder}/{filename}")

    @app.get("/demo/{media_path:path}", include_in_schema=False)
    async def demo_media(media_path: str):
        return media_response(f"/demo/{media_path}")

    @app.get("/api/v1/projects/{project_id}", include_in_schema=False)
    async def legacy_project(project_id: str):
        if not re.fullmatch(r"proj_\d{8}_[a-z0-9]{4}", project_id):
            raise HTTPException(404, "找不到历史项目。")
        database = settings.coffee_legacy_root / "projects.sqlite3"
        if not database.is_file():
            raise HTTPException(404, "找不到历史项目。")
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as connection:
            row = connection.execute("SELECT snapshot FROM projects WHERE project_id = ?", (project_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "找不到历史项目。")
        return Response(content=f'{{"ok":true,"request_id":"legacy","data":{row[0]}}}', media_type="application/json")

    return app


app = create_app()

if __name__ == "__main__":
    config = app.state.settings
    uvicorn.run(app, host=config.server_host, port=config.server_port, workers=1)
