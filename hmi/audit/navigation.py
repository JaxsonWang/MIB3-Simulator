"""在本机 MMI 预览页用真实点击、滑动和滚轮导航，不直接改写原厂路由或应用状态"""

import asyncio
from pathlib import Path
import re
from time import monotonic
from uuid import uuid4

from playwright.async_api import Page


_OBSERVE = Path(__file__).with_name("observe.js").read_text(encoding="utf-8")
_BLOCKED = re.compile(
    r"道路救援|紧急|救援|人工地点查询|呼叫|拨号|联系人|通话|发送|登录|注册|解绑|"
    r"密码|账户|个人资料|隐私|授权|激活|购买|付费|支付|确认|开始充电|导入|导出|"
    r"恢复|删除|清除|屏幕清洁|维修|执行维护|更新|安装|升级|复位|重置|重启|格式化|SOS|eCall|"
    r"\b(?:GEM|REM)\b|Audio\s*Dump|工程模式|工程菜单|开发者|调试|诊断|导出日志",
    re.I,
)
_PRIVATE = re.compile(
    r"(?<![\w.-])[\w.+-]+@[\w.-]+|(?<![A-Za-z0-9])[A-HJ-NPR-Z0-9]{17}(?![A-Za-z0-9])|"
    r"(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|\b\d{7,}\b|[-+]?\d{1,3}\.\d{5,}",
    re.I,
)


def _safe(value: str) -> str:
    return _PRIVATE.sub("[已隐藏]", value)


def _filename(value: str) -> str:
    return re.sub(r"[^\w-]", "_", _safe(value))[:48]


class Navigator:
    """绑定一个隔离的测试页面，调用方负责启动本机服务器和选定模拟配置"""

    def __init__(self, page: Page, output: Path, prefix: str):
        self.page = page
        self.output = Path(output)
        self.prefix = _filename(prefix)
        self.frame = page.locator("#mmi")
        self._disabled = set()
        self.transition = ""

    async def _read(self):
        return await self.frame.evaluate(_OBSERVE, timeout=2500)

    async def _settle(self, before=None, *, track=False):
        # 动画中先出现标题，车辆菜单还需等待所有服务首次提供可见性
        deadline = monotonic() + 4.5
        if before:
            await asyncio.sleep(0.38)
        while True:
            view = await self._read()
            if track and view["url"] != before["url"] and not self.transition:
                self.transition = _safe(view["url"])
            if view["status"] not in {"blank", "loading"} and (
                not before or self._changed(before, view)
            ):
                if not before:
                    return view
                await asyncio.sleep(0.1)
                latest = await self._read()
                if not self._changed(view, latest) and latest["status"] == view["status"]:
                    return latest
            if monotonic() >= deadline:
                return view
            await asyncio.sleep(0.15)

    @staticmethod
    def _changed(before, after):
        return any(before.get(key) != after.get(key) for key in ("url", "screen", "title", "text"))

    async def observe(self) -> dict:
        view = await self._settle()
        return {key: _safe(view[key]) for key in ("url", "title", "text", "status", "note")}

    async def _swipe(self, grid, forward):
        start, end = grid["right"], grid["left"]
        if not forward:
            start, end = end, start
        mouse = self.page.mouse
        await mouse.move(*start)
        await mouse.down()
        try:
            await mouse.move(*end, steps=14)
        finally:
            await mouse.up()
        await asyncio.sleep(0.42)
        return await self._read()

    async def _scroll(self, area, forward):
        await self.page.mouse.move(*area["xy"])
        amount = round(area["size"] * 0.75) if forward else -area["max"]
        await self.page.mouse.wheel(0, amount)
        await asyncio.sleep(0.22)
        return await self._read()

    async def _pages(self, view):
        # 菜单记忆上次打开的分页，每次发现从第一页开始
        for _ in range(6):
            grid = view.get("grid")
            if not grid or grid["index"] == grid["first"]:
                break
            view = await self._swipe(grid, grid["index"] < grid["first"])
        for _ in range(8):
            yield view
            grid = view.get("grid")
            if not grid or grid["index"] >= grid["last"]:
                break
            view = await self._swipe(grid, True)
            if view.get("grid", {}).get("index") == grid["index"]:
                break
        for index, area in enumerate(view["lists"][:3]):
            if area["top"] > 1:
                view = await self._scroll(area, False)
                yield view
            for _ in range(12):
                if index >= len(view["lists"]):
                    break
                area = view["lists"][index]
                if area["top"] >= area["max"] - 1:
                    break
                view = await self._scroll(area, True)
                if index >= len(view["lists"]) or view["lists"][index]["top"] <= area["top"]:
                    break
                yield view

    async def entries(self) -> list[str]:
        labels = {}
        self._disabled.clear()
        async for view in self._pages(await self._settle()):
            for item in view["entries"]:
                label = _safe(item["label"])
                labels[label] = None
                if item["disabled"]:
                    self._disabled.add(label)
        return list(labels)

    def blocked(self, label: str) -> bool:
        """禁点项也列入发现结果，由报告明确标为跳过"""
        return label in self._disabled or bool(_BLOCKED.search(label)) or "[已隐藏]" in label

    async def open(self, label: str) -> bool:
        self.transition = ""
        if _BLOCKED.search(label) or "[已隐藏]" in label:
            raise ValueError("此入口不允许自动点击")
        current = await self._settle()
        if not any(item["label"] == label for item in current["entries"]):
            async for current in self._pages(current):
                if any(item["label"] == label for item in current["entries"]):
                    break
            else:
                raise ValueError("当前页面未找到指定入口")
        item = next(entry for entry in current["entries"] if entry["label"] == label)
        if item["disabled"]:
            raise ValueError("当前入口已禁用")
        await self.page.mouse.click(*item["xy"])
        after = await self._settle(current, track=True)
        return self._changed(current, after)

    async def restart(self, scenario):
        """某些全屏应用不显示返回入口，仅在此时重载隔离预览并重新应用原场景"""
        from .runner import configure, start

        await start(self.page, self.page.url)
        await configure(self.page, scenario=scenario)

    async def home(self):
        view = await self._read()
        if view.get("screen") == "statusbar" and view.get("back"):
            await self.page.mouse.click(*view["back"])
            view = await self._settle(view)
        # 应用会恢复上次离开的子页，先逐级回退才能重新从入口遍历
        for _ in range(8):
            if not view.get("back") or view["url"] == "#/main/home":
                break
            await self.page.mouse.click(*view["back"])
            previous, view = view, await self._settle(view)
            if not self._changed(previous, view):
                break
        if view["url"] != "#/main/home" and view["home"]:
            await self.page.mouse.click(*view["home"])
            view = await self._settle(view)
        if view["url"] != "#/main/home":
            raise ValueError("未能返回 MMI 主屏")
        grid = view.get("grid")
        if grid and view["url"] == "#/main/home" and grid["index"] != grid["first"]:
            await self._swipe(grid, grid["index"] < grid["first"])

    async def back(self):
        view = await self._read()
        if view.get("back"):
            await self.page.mouse.click(*view["back"])
            await self._settle(view)
        else:
            await self.home()

    async def capture(self, name: str) -> str:
        directory = self.output / "screenshots"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{self.prefix}-{_filename(name)}-{uuid4().hex[:10]}.png"
        sensitive = self.page.frame_locator("#mmi").get_by_text(_PRIVATE)
        clip = await self.frame.bounding_box(timeout=2500)
        if not clip:
            raise ValueError("无法定位 MMI 截图区域")
        await self.page.screenshot(path=path, clip=clip, timeout=4500, mask=[sensitive])
        return path.relative_to(self.output).as_posix()
