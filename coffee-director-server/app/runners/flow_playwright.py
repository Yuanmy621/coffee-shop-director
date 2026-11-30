"""Optional adapter for running one Flow task through a dedicated Chrome profile."""

import asyncio
import os
import re
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from app.config import Settings
from app.media import MediaError, probe, resolve_media, stream_info
from app.schemas import ShootPackage

if TYPE_CHECKING:
    from playwright.async_api import Download, Locator, Page

Progress = Callable[[int, str], Awaitable[None]]
CHOICE_ROLES = ("button", "tab", "menuitem", "option", "radio")
FLOW_PROJECT = re.compile(r"^/fx/(?:[a-z]{2}(?:-[a-z]{2})?/)?tools/flow/projects?/[^/?#]+/?$", re.I)
SETTINGS_LABEL = re.compile(
    r"^(?:Generation settings|Video settings|Settings|生成设置|视频设置|设置|"
    r"Nano Banana(?: Pro| 2)?|(?:Gemini )?Omni Flash[^\n]*|Veo 3\.1[^\n]*)$",
    re.I,
)
_browser_lock = asyncio.Lock()


class FlowAutomationError(RuntimeError):
    def __init__(self, message: str, *, submitted: bool = False) -> None:
        super().__init__(message)
        self.submitted = submitted


def _is_flow_project(url: str) -> bool:
    parsed = urlsplit(url)
    return (
        parsed.scheme == "https"
        and parsed.netloc == "labs.google"
        and bool(FLOW_PROJECT.fullmatch(parsed.path))
    )


def _labels(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"^(?:{pattern})$", re.I)


async def _visible(
    scope: "Page | Locator", names: re.Pattern[str], roles: tuple[str, ...] = CHOICE_ROLES
) -> "Locator | None":
    combined = scope.get_by_role(roles[0], name=names)
    for role in roles[1:]:
        combined = combined.or_(scope.get_by_role(role, name=names))
    combined = combined.filter(visible=True)
    count = await combined.count()
    if count > 1:
        raise FlowAutomationError(f"Flow 中出现多个「{names.pattern}」控件，已保留拍摄任务包。")
    return combined if count == 1 else None


async def _control(
    scope: "Page | Locator", names: re.Pattern[str], timeout: float = 5,
    roles: tuple[str, ...] = CHOICE_ROLES,
) -> "Locator":
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if control := await _visible(scope, names, roles):
            return control
        await asyncio.sleep(0.15)
    raise FlowAutomationError("当前 Flow 界面控件无法识别，已保留拍摄任务包。")


async def _require_project(page: "Page") -> None:
    captcha = page.locator('iframe[title*="challenge" i], iframe[src*="/challenge" i]').filter(visible=True)
    if urlsplit(page.url).hostname == "accounts.google.com" or await captcha.count():
        raise FlowAutomationError("Flow 需要登录或完成验证码，请在 Chrome 中继续。")
    if not _is_flow_project(page.url):
        raise FlowAutomationError("未打开已登录的 Google Flow 项目，请检查 Chrome 配置。")
    sign_in = page.get_by_role("button", name=_labels(r"Sign in|Log in|登录")).filter(visible=True)
    if await sign_in.count():
        raise FlowAutomationError("Flow 需要登录，请在专用 Chrome 配置中登录后重试。")


async def _preference(page: "Page", option: str, opener: str) -> None:
    target = _labels(option)
    if choice := await _visible(page, target):
        if await choice.get_attribute("aria-checked") == "true" or await choice.get_attribute("aria-selected") == "true":
            return
        await choice.click()
        return
    menu = await _visible(page, _labels(opener))
    if menu is None:
        await (await _control(page, SETTINGS_LABEL)).click()
        menu = await _visible(page, _labels(opener))
    if menu is not None:
        await menu.click()
    await (await _control(page, target)).click()


async def _prepare_settings(page: "Page", package: ShootPackage) -> None:
    if await _visible(page, _labels(r"Video|视频|影片")) is None:
        await (await _control(page, SETTINGS_LABEL)).click()
    await (await _control(page, _labels(r"Video|视频|影片"))).click()
    frames = _labels(r"Frames(?: to Video)?|帧|首尾帧")
    if await _visible(page, frames) is None:
        await (await _control(page, SETTINGS_LABEL)).click()
    await (await _control(page, frames)).click()
    await _preference(page, r"Veo\s*3\.1\s*[-–]?\s*Lite(?:\s*\(.+\))?", r"Model|Video model|模型|视频模型")
    await _preference(page, r"Portrait(?:\s*\(9:16\))?|9:16|竖屏(?:\s*\(9:16\))?", r"Aspect ratio|Orientation|画幅|宽高比")
    await _preference(page, r"1|×1|x1|1 output|1 个结果", r"Outputs(?: per prompt)?|Number of outputs|输出数量|生成数量")
    seconds = package.recommended_clip_sec
    await _preference(page, rf"{seconds}\s*(?:s|seconds?|秒)", r"Duration|Generation length|时长|生成时长")


async def _upload_frame(page: "Page", slot: str, path: Path) -> None:
    chinese = "首帧" if slot == "start" else "尾帧"
    add_label = _labels(rf"Add {slot} frame|添加{chinese}")
    replace_label = _labels(rf"Replace {slot} frame|Change {slot} frame|更换{chinese}")
    old_frame = await _visible(page, replace_label)
    slot_control = old_frame or await _control(page, add_label)
    preview_container = slot_control.locator("xpath=..")
    before = await preview_container.locator("img").evaluate_all("images => images.map(image => image.src)")
    event = asyncio.get_running_loop().create_future()

    def receive(chooser) -> None:
        if not event.done():
            event.set_result(chooser)

    page.on("filechooser", receive)
    try:
        await slot_control.click()
        async with asyncio.timeout(8):
            while not event.done():
                upload = await _visible(page, _labels(r"Upload media|Upload image|Upload|上传媒体|上传图片|上传"))
                if upload is not None:
                    await upload.click()
                    break
                await asyncio.sleep(0.15)
            chooser = await event
            await chooser.set_files(path)
    finally:
        page.remove_listener("filechooser", receive)

    deadline = asyncio.get_running_loop().time() + 15
    while asyncio.get_running_loop().time() < deadline:
        await _require_project(page)
        remove_label = _labels(rf"Remove {slot} frame|移除{chinese}|清除{chinese}")
        after_slot = await _visible(page, replace_label)
        remove_control = await _visible(page, remove_label)
        if old_frame is None and (after_slot is not None or remove_control is not None):
            return
        if await page.get_by_alt_text(path.name, exact=True).filter(visible=True).count():
            return
        add_control = await _visible(page, add_label)
        preview = after_slot or remove_control or add_control
        if preview is not None:
            sources = await preview.locator("xpath=..").locator("img").evaluate_all(
                "images => images.map(image => image.src)"
            )
            if any(source and source not in before for source in sources):
                return
        await asyncio.sleep(0.2)
    raise FlowAutomationError("Flow 未确认参考帧已加入，已保留拍摄任务包。")


async def _video_sources(page: "Page") -> list[str]:
    return await page.locator("video").evaluate_all(
        "videos => videos.map(video => video.currentSrc || video.getAttribute('src') || '')"
    )


async def _wait_video(page: "Page", baseline: set[str], timeout: float) -> "Locator":
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        await _require_project(page)
        sources = await _video_sources(page)
        new = [index for index, source in enumerate(sources) if source and source not in baseline]
        if len(new) > 1:
            raise FlowAutomationError("Flow 返回多个未识别的结果，请手动选择本镜片段。")
        if new:
            clip = page.locator("video").nth(new[0])
            if await clip.is_visible():
                return clip
        await asyncio.sleep(0.7)
    raise FlowAutomationError("等待 Flow 视频超时，请查看 Flow 原任务。")


async def _download_menu(page: "Page", clip: "Locator") -> "Download":
    await clip.hover()
    parents = clip
    more = None
    for _ in range(6):
        parents = parents.locator("xpath=..")
        try:
            more = await _visible(parents, _labels(r"More(?: options| actions)?|Options|更多(?:操作|选项)?"))
        except FlowAutomationError:
            break
        if more is not None:
            break
    if more is None:
        raise FlowAutomationError("无法确认新片段的下载菜单，请在 Flow 中手动下载。")

    await more.click()
    menu = await _control(page, _labels(r"Download(?: video)?|下载(?:视频)?"))
    event = asyncio.get_running_loop().create_future()

    def receive(download) -> None:
        if not event.done():
            event.set_result(download)

    page.on("download", receive)
    try:
        await menu.click()
        async with asyncio.timeout(30):
            while not event.done():
                quality = await _visible(page, _labels(r"Original|Original quality|原始(?:质量|分辨率)?"))
                if quality is None:
                    quality = await _visible(page, _labels(r"720p(?: \(Original\))?"))
                if quality is not None:
                    await quality.click()
                    break
                await asyncio.sleep(0.15)
            return await event
    finally:
        page.remove_listener("download", receive)


async def _save_clip(settings: Settings, download: "Download", destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, prefix=".flow-download-", suffix=".part", delete=False) as temp:
        staged = Path(temp.name)
    try:
        await download.save_as(staged)
        metadata = await probe(settings, staged)
        video, _ = stream_info(metadata, "video")
        width, height = int(video.get("width", 0)), int(video.get("height", 0))
        formats = metadata.get("format", {}).get("format_name", "").split(",")
        if "mp4" not in formats or not height or abs(width / height - 9 / 16) > .02:
            raise FlowAutomationError("Flow 下载文件不是可用的 9:16 MP4，请手动回传。")
        with suppress(FileExistsError):
            os.link(staged, destination)
        return destination
    finally:
        staged.unlink(missing_ok=True)


async def run_playwright(
    settings: Settings, package: ShootPackage, inbox: Path, on_progress: Progress
) -> Path:
    """Run exactly one opted-in job and leave the same versioned bridge package on failure."""
    profile = settings.flow_chrome_profile
    project_url = settings.flow_project_url
    if not profile or not profile.is_dir() or not project_url or not _is_flow_project(project_url):
        raise FlowAutomationError("请配置已登录的专用 Chrome 用户目录和 Google Flow 项目链接。")
    if not package.first_frame_url or (
        package.generation_mode == "first_last_frame" and not package.last_frame_url
    ):
        raise FlowAutomationError("Flow 参考帧尚未准备好，请补齐后使用任务包。")
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.mp4", package.target_filename):
        raise FlowAutomationError("Flow 回传文件名无效。")
    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError as error:
        raise FlowAutomationError("尚未安装 Flow 自动化的可选 Playwright 依赖。") from error

    submitted = False
    try:
        frame = resolve_media(settings, package.first_frame_url)
        last = resolve_media(settings, package.last_frame_url) if package.last_frame_url else None
        async with _browser_lock, async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                profile, channel="chrome", headless=False, locale="en-US", accept_downloads=True, timeout=20_000,
            )
            try:
                page = context.pages[0] if context.pages else await context.new_page()
                page.set_default_timeout(7_000)
                await page.goto(project_url, wait_until="domcontentloaded", timeout=20_000)
                await _require_project(page)
                if urlsplit(page.url).path.rstrip("/").split("/")[-1] != urlsplit(project_url).path.rstrip("/").split("/")[-1]:
                    raise FlowAutomationError("Flow 打开的项目与配置不一致，请手动回传。")
                await on_progress(18, "已连接 Google Flow 项目")
                await _prepare_settings(page, package)
                await _upload_frame(page, "start", frame)
                if last:
                    await _upload_frame(page, "end", last)
                else:
                    remove_last = await _visible(page, _labels(r"Remove end frame|移除尾帧|清除尾帧"))
                    if remove_last is not None:
                        await remove_last.click()
                await _require_project(page)

                prompt = await _control(
                    page,
                    _labels(
                        r"Prompt|Enter a prompt|Describe your video|What do you want to create\??|输入提示词|描述视频"
                    ),
                    roles=("textbox",),
                )
                await prompt.fill(package.compiled_veo_prompt)
                generate = await _control(page, _labels(r"Generate(?: video)?|生成(?:视频)?"))
                baseline = set(await _video_sources(page))
                submitted = True
                await generate.click()
                await on_progress(35, "已提交 Veo，等待 Flow 出片")
                clip = await _wait_video(page, baseline, settings.flow_timeout_sec)
                await on_progress(85, "正在下载本镜 MP4")
                download = await _download_menu(page, clip)
                return await _save_clip(settings, download, inbox / package.target_filename)
            finally:
                with suppress(PlaywrightError):
                    await context.close()
    except FlowAutomationError as error:
        raise FlowAutomationError(str(error), submitted=submitted) from error
    except (PlaywrightError, TimeoutError, MediaError, OSError, ValueError) as error:
        raise FlowAutomationError("Flow 自动拍摄或下载中断，已保留任务包方便回传。", submitted=submitted) from error
