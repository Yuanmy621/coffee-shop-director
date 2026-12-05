"""Single-process JSON snapshots and bounded project event fanout."""

import asyncio
import re
from collections import defaultdict
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, TypeVar
from uuid import uuid4

from .pipeline.s2_director import rebuild_transitions
from .pipeline.s3_prompt_compiler import compile_shot, refresh_legacy_prompt, sanitize_veo_prompt
from .schemas import Project, ProjectCreate, now

T = TypeVar("T")
DIRECTORIES = ("raw", "normalized", "assets", "flow_inbox", "shots", "audio", "exports", "projects")
PROJECT_ID = re.compile(r"proj_[0-9a-f]{32}")
Event = dict[str, Any]


class ProjectNotFound(LookupError):
    pass


class ProjectStore:
    def __init__(self, root: Path, skills_root: Path):
        self.root = root
        self.skills_root = skills_root
        self.directory = root / "projects"
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.subscribers: dict[str, set[asyncio.Queue[Event]]] = defaultdict(set)
        self.sequence = 0
        for directory in DIRECTORIES:
            (root / directory).mkdir(parents=True, exist_ok=True)

    def _path(self, project_id: str) -> Path:
        if not PROJECT_ID.fullmatch(project_id):
            raise ProjectNotFound(project_id)
        return self.directory / f"{project_id}.json"

    def _write(self, project: Project) -> None:
        validated = Project.model_validate(project.model_dump())
        destination = self._path(validated.project_id)
        with NamedTemporaryFile(dir=self.directory, suffix=".tmp", delete=False) as temporary:
            path = Path(temporary.name)
            try:
                temporary.write(validated.model_dump_json().encode())
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        try:
            path.replace(destination)
        finally:
            path.unlink(missing_ok=True)

    def create(self, request: ProjectCreate) -> Project:
        project = Project(project_id=f"proj_{uuid4().hex}", **request.model_dump())
        self._write(project)
        return project

    def get(self, project_id: str) -> Project:
        path = self._path(project_id)
        try:
            project = Project.model_validate_json(path.read_bytes())
        except FileNotFoundError as exc:
            raise ProjectNotFound(project_id) from exc
        if (any(not shot.transition_entry_cue for shot in project.shots)
                or any(cut.ffmpeg_filter is None for cut in project.transitions)):
            rebuild_transitions(project, self.skills_root)
        for index, shot in enumerate(project.shots):
            shot = refresh_legacy_prompt(project, shot, self.skills_root)
            shot.compiled_veo_prompt = sanitize_veo_prompt(project, shot.compiled_veo_prompt, shot)
            if package := shot.pending_shoot:
                prompt = sanitize_veo_prompt(project, package.compiled_veo_prompt, shot)
                package.compiled_veo_prompt = prompt or compile_shot(project, shot, self.skills_root).compiled_veo_prompt
            project.shots[index] = shot
        return project

    def project_ids(self) -> list[str]:
        return [path.stem for path in self.directory.glob("proj_*.json") if PROJECT_ID.fullmatch(path.stem)]

    async def edit(self, project_id: str, change: Callable[[Project], T]) -> tuple[Project, T]:
        self.get(project_id)
        async with self.locks[project_id]:
            project = self.get(project_id)
            result = change(project)
            project.state_version += 1
            project.updated_at = now()
            self._write(project)
            return project, result

    def publish(self, project_id: str, kind: str, **data: Any) -> Event:
        self.sequence += 1
        event = {"id": self.sequence, "type": kind, "project_id": project_id, **data}
        for queue in tuple(self.subscribers.get(project_id, ())):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait({"id": self.sequence, "type": "resync", "project_id": project_id})
            else:
                queue.put_nowait(event)
        return event

    @asynccontextmanager
    async def listen(self, project_id: str) -> AsyncIterator[asyncio.Queue[Event]]:
        self.get(project_id)
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=64)
        self.subscribers[project_id].add(queue)
        try:
            yield queue
        finally:
            self.subscribers[project_id].discard(queue)
            if not self.subscribers[project_id]:
                del self.subscribers[project_id]
