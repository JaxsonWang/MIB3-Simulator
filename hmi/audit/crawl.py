"""按可见菜单逐层点击，区分实际到达的页面、跳过项和无法验证的路径"""

import asyncio
import re

from playwright.async_api import Error as BrowserError


# 普通场景完整遍历，另外三次专门检查互斥装备和不同动力的入口
SCENARIO_TARGETS = {
    "rs": ("RS 监视器", re.compile(r"RS.*监视", re.I)),
    "ev": ("充电", re.compile(r"充电|e-tron", re.I)),
    "phev": ("充电和效率", re.compile(r"充电和效率|e-tron", re.I)),
}
MAX_CLICKS = 250
MAX_SECONDS = 1700


def _in_scope(scenario, path, label):
    if scenario == "normal" or len(path) > 1:
        return True
    if not path:
        return label == "车辆"
    if scenario == "rs":
        return bool(SCENARIO_TARGETS[scenario][1].search(label))
    return bool(re.search(r"充电|e-tron|节能辅助|车辆数据|设置和服务", label, re.I))


def _screen(page):
    # 同一个路径可能承载多个标题不同的子页，翻页导致的正文变化不应重复遍历
    return page["url"], page["title"]


def _record(scenario, path, page, status=None, reason="", screenshot=""):
    return {
        "scenario": scenario,
        "path": list(path),
        "url": page.get("url", ""),
        "title": page.get("title", ""),
        "text": page.get("text", "")[:600],
        "status": status or page["status"],
        "reason": reason,
        "screenshot": screenshot,
        "entries": [],
    }


class _MenuWalk:
    def __init__(self, nav, scenario, max_depth):
        self.nav = nav
        self.scenario = scenario
        self.max_depth = max_depth
        self.checks = []
        self.visited = {}
        self.clicks = 0

    def pending(self, path, status, reason):
        # 未进入的目标不借用父页的 URL 和截图，避免报告误认已覆盖
        self.checks.append(_record(self.scenario, path, {}, status, reason))

    async def restore(self, path, parent):
        """优先点原厂返回，弹层或跨应用返回失败时，从主屏重放已确认路径"""
        try:
            await self.nav.back()
            if _screen(await self.nav.observe()) == _screen(parent):
                return
        except (BrowserError, ValueError) as error:
            parent["reason"] = f"返回失败，改从主屏重走 · {str(error)[:160]}"
        try:
            await self.nav.home()
            await self.replay(path, parent)
        except (BrowserError, ValueError) as error:
            parent["reason"] = f"原厂返回未恢复菜单，重载当前场景 · {str(error)[:160]}"
            await self.nav.restart(self.scenario)
            await self.replay(path, parent)

    async def replay(self, path, parent):
        for label in path:
            if not await self.nav.open(label):
                raise ValueError(f"无法重新进入 {label}")
        if _screen(await self.nav.observe()) != _screen(parent):
            raise ValueError("返回后的页面与原菜单不符")

    async def visit(self, path, changed=True):
        page = await self.nav.observe()
        entry = _record(self.scenario, path, page)
        self.checks.append(entry)
        entry["screenshot"] = await self.nav.capture(f"{len(self.checks):04d}")
        note = f"模拟器提示 · {page['note']}" if page.get("note") else ""
        if not changed:
            if self.nav.transition:
                entry.update(status="error", reason=f"曾进入 {self.nav.transition}，随后退回原页面")
            else:
                entry.update(status="unresponsive", reason="点击后原厂页面未变化")
            if note:
                entry["reason"] += " ｜ " + note
            return
        entry["reason"] = note
        # 个别设置页即使给出“未连接”提示，仍可能提供可进入的设备管理子页
        if entry["status"] not in {"ok", "unavailable"}:
            return

        identity = _screen(page)
        if identity in self.visited:
            first = " → ".join(self.visited[identity]) or "主屏"
            entry.update(status="duplicate", reason=f"已从 {first} 进入同一页面")
            return
        self.visited[identity] = path
        labels = list(dict.fromkeys(await self.nav.entries()))
        entry["entries"] = labels
        if not path:
            # 先到达核心入口，避免外围应用的等待消耗主要路线的检查时间
            labels.sort(key=lambda label: {"车辆": 0, "设置": 1}.get(label, 2))
        if not path and "车辆" not in labels:
            self.pending(("车辆",), "uncovered", "主屏未发现车辆入口")
        if not path and self.scenario == "normal" and "设置" not in labels:
            self.pending(("设置",), "uncovered", "主屏未发现设置入口")
        if path == ("设置", "显示和亮度", "Audi 虚拟驾驶舱") and "配置" not in labels:
            self.pending(path + ("配置",), "uncovered", "该布局未显示配置入口")
        if path == ("车辆",) and self.scenario in SCENARIO_TARGETS:
            expected, pattern = SCENARIO_TARGETS[self.scenario]
            if not any(pattern.search(label) for label in labels):
                self.pending(path + (expected,), "uncovered", "当前场景未识别到预期入口")

        remaining = [label for label in labels if _in_scope(self.scenario, path, label)]
        blocked = {label for label in remaining if self.nav.blocked(label)}
        lost = ""
        for label in remaining:
            target = path + (label,)
            if label in blocked:
                self.pending(target, "skipped", "入口已禁用或可能触发敏感操作")
            elif len(path) >= self.max_depth:
                self.pending(target, "uncovered", "达到遍历深度上限")
            elif self.clicks >= MAX_CLICKS:
                self.pending(target, "uncovered", "达到单场景点击上限")
            elif lost:
                self.pending(target, "uncovered", lost)
            else:
                self.clicks += 1
                changed = True
                count = len(self.checks)
                try:
                    changed = await self.nav.open(label)
                    await self.visit(target, changed)
                except (BrowserError, ValueError, OSError) as error:
                    reason = f"访问失败 · {str(error)[:300]}"
                    if count == len(self.checks):
                        self.pending(target, "error", reason)
                    else:
                        self.checks[count].update(status="error", reason=reason)
                if changed and self.clicks < MAX_CLICKS:
                    try:
                        await self.restore(path, entry)
                    except (BrowserError, ValueError) as error:
                        lost = f"未能返回上级菜单 · {str(error)[:180]}"


async def crawl(nav, scenario: str, max_depth: int) -> list[dict]:
    """入口为已应用目标配置的本机 HMI，主屏深度为 0，保留每次点击的观察结果"""
    walk = _MenuWalk(nav, scenario, max_depth)
    try:
        await asyncio.wait_for(walk.visit(()), timeout=MAX_SECONDS)
    except asyncio.TimeoutError:
        walk.pending((), "uncovered", "达到单场景时间上限，后续路径未检查")
    return walk.checks
