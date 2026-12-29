"""在隔离的无头浏览器中实际操作离线 HMI，记录车型与菜单的验收结果"""

import asyncio
import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import sys
from tempfile import mkdtemp
from threading import Thread
from urllib.parse import urlsplit

from ..firmware import Firmware
from ..server import HmiServer
from .report import FAILURES, matrix_status, write_report


@contextmanager
def local_hmi(root, slot):
    """先关闭浏览器及其请求，再释放本次任务独占的端口和只读映射"""
    with Firmware(root, slot) as firmware, HmiServer(firmware, 0) as server:
        thread = Thread(target=server.serve_forever, name="audit-http")
        thread.start()
        try:
            yield firmware, f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            thread.join()


async def open_page(browser, url, errors):
    page = await browser.new_page(
        viewport={"width": 1920, "height": 900},
        service_workers="block", accept_downloads=False, locale="zh-CN",
    )
    page.set_default_timeout(12000)

    async def local_only(route):
        if route.request.url.startswith(url):
            await route.continue_()
        else:
            await route.abort("blockedbyclient")

    def report_response(response):
        if response.status >= 400 and len(errors) < 40:
            errors.append(f"HTTP {response.status} {urlsplit(response.url).path[:240]}")

    def report_error(error):
        if len(errors) < 40:
            errors.append(str(error)[:500])

    await page.context.route("**/*", local_only)
    page.on("pageerror", report_error)
    page.on("response", report_response)
    return page


async def start(page, url):
    await page.goto(url, wait_until="domcontentloaded")
    await page.locator("#running.ready").wait_for(timeout=25000)
    await page.locator("#model:enabled").wait_for()


async def configure(page, model=None, scenario=None):
    if model is not None:
        await page.locator('input[name="mode"][value="model"]').check()
        await page.locator("#model").select_option(str(model))
    elif scenario == "rs":
        await page.locator("#monitor").select_option("rs")
    elif scenario in ("ev", "phev"):
        await page.locator("#power").select_option(scenario)
    if model is not None or scenario != "normal":
        await page.locator("#apply").click()
        await page.locator("#running.ready").wait_for(timeout=25000)
    config = await page.evaluate("() => window.mib3Config")
    if model is not None and (config["model"] != model or config["mode"] != "model"):
        raise ValueError("车型配置未生效")
    if scenario is not None:
        power = scenario if scenario in ("ev", "phev") else "ice"
        if config["power"] != power or config["equipment"]["rs"] != (scenario == "rs"):
            raise ValueError("菜单场景配置未生效")
    return config


async def matrix(page, item, output):
    """以真实菜单及状态回读为准，不依靠路由跳转或直接赋值代替点击"""
    from playwright.async_api import expect

    item["step"] = "应用车型"
    item["config"] = await configure(page, model=item["id"])
    frame = page.frame_locator("#mmi")

    async def click_visible(target):
        # 原厂画布固定尺寸，Locator.click 的自动滚动会推移内层文档
        await expect(target).to_be_in_viewport()
        box = await target.bounding_box()
        if not box:
            raise ValueError("原厂菜单项不可见")
        await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

    async def capture(label, screen_id, file):
        item["step"] = label
        screen = frame.locator(f'au3-screen[id="Screen:{screen_id}"]')
        await screen.wait_for()
        marker = {"HOME": "车辆", "CAR_MAIN": "Audi 驾驶模式选择",
                  "CAR_DRIVE_SELECT_MAIN": "动态", "SETUP_MAIN": "显示和亮度"}[screen_id]
        await screen.get_by_text(marker, exact=True).first.wait_for()
        # 原厂切换期间会并存前后两个页面，待旧视图卸载后再截图
        await frame.locator("au3-screen").nth(1).wait_for(state="detached")
        await screen.evaluate("""async node => {
            const running = node.ownerDocument.getAnimations().filter(a =>
                a.playState === 'running' && a.effect.getComputedTiming().endTime < 1500);
            await Promise.allSettled(running.map(a => a.finished));
        }""")
        path = f"screenshots/{item['id']}-{file}.jpg"
        bounds = await page.locator("#mmi").bounding_box()
        if not bounds:
            raise ValueError("原厂画布不可见")
        await page.screenshot(path=output / path, clip=bounds, quality=85, type="jpeg")
        item["checks"].append({"title": label, "screenshot": path, "text": (await screen.inner_text())[:500]})
        return screen

    home = await capture("主屏", "HOME", "home")
    item["step"] = "打开车辆"
    await click_visible(home.locator('au3-home-screen-tile[id="Car"]'))
    car = await capture("车辆", "CAR_MAIN", "car")
    # 原厂先渲染标题，再填充列表；只对同一菜单中应当互斥的入口做精确比较
    labels = item["checks"][-1]["text"].splitlines()
    energy = {"ice": {"节能辅助"}, "phev": {"充电和效率"}, "ev": {"充电", "节能辅助"}}
    expected = energy[item["power"]] | {"RS 监视器" if item["rs"] else "车辆数据"}
    observed = set(labels) & {"车辆数据", "RS 监视器", "充电和效率", "充电", "节能辅助"}
    item["checks"][-1].update(expected=sorted(expected), observed=sorted(observed))
    if expected != observed:
        item["errors"].append(f"车辆入口不匹配，预期 {sorted(expected)}，实际 {sorted(observed)}")
    item["step"] = "打开驾驶模式"
    await click_visible(car.get_by_text("Audi 驾驶模式选择", exact=True))
    drive = await capture("驾驶模式", "CAR_DRIVE_SELECT_MAIN", "drive")
    item["step"] = "切换并回读动态模式"
    await click_visible(drive.get_by_text("动态", exact=True))
    await expect(page.locator('[data-key="driveMode"]')).to_have_value("动态")
    item["checks"].append({"title": "驾驶模式回读", "text": "在原厂页面选择动态，虚拟车辆同步为动态"})
    item["step"] = "返回主屏并打开设置"
    await click_visible(frame.locator("#native-home"))
    await frame.locator("au3-screen").nth(1).wait_for(state="detached")
    await click_visible(home.locator('au3-home-screen-tile[id="Settings"]'))
    await capture("设置", "SETUP_MAIN", "settings")


async def inspect_item(browser, url, output, item, depth):
    from playwright.async_api import Error

    errors = item["errors"]
    page = await open_page(browser, url, errors)
    try:
        item["step"] = "载入默认主屏"
        await start(page, url)
        if item["kind"] == "matrix":
            await asyncio.wait_for(matrix(page, item, output), timeout=90)
        else:
            from .navigation import Navigator
            from .crawl import crawl

            scenario = item["id"]
            item["step"] = "应用菜单场景"
            item["config"] = await configure(page, scenario=scenario)
            nav = Navigator(page, output, scenario)
            item["step"] = "遍历菜单"
            item["checks"] = await asyncio.wait_for(crawl(nav, scenario, depth), timeout=1800)
        if item["kind"] == "matrix":
            item["status"] = matrix_status(item)
        else:
            failed = any(check["status"] in FAILURES for check in item["checks"])
            item["status"] = "error" if errors or failed else "ok"
    except (Error, asyncio.TimeoutError, ValueError, AssertionError) as error:
        item["status"] = "error"
        errors.append(f"{item['step']} · {str(error)[:700] or '超过任务时限'}")
        if not page.is_closed():
            screenshot = f"screenshots/{item['id']}-error.jpg"
            try:
                await page.screenshot(path=output / screenshot, type="jpeg", quality=85, timeout=4000)
                item["screenshot"] = screenshot
            except Error as capture_error:
                errors.append(f"错误截图失败 · {str(capture_error)[:160]}")
    finally:
        await page.close()


def validate_catalog(models, labels):
    """车型编号会用于本地文件名，入队前只保留核对过的目录字段"""
    if not isinstance(models, list) or not isinstance(labels, dict) or len(models) != 60 or len(labels) != 60:
        raise ValueError("当前 GUI 预期 60 项车型，原厂目录或车型选项不完整")
    catalog = []
    seen = set()
    for position, model in enumerate(models, 1):
        if not isinstance(model, dict):
            raise ValueError(f"车型目录第 {position} 项格式无效")
        model_id = model.get("id")
        if type(model_id) is not int or not 10000 <= model_id <= 99999 or model_id in seen:
            raise ValueError(f"车型目录第 {position} 项须使用不重复的五位整数编号")
        seen.add(model_id)
        name, rs, power = model.get("name"), model.get("rs"), model.get("power")
        label = labels.get(str(model_id))
        if not all(isinstance(text, str) and text.strip() for text in (name, label)):
            raise ValueError(f"车型 {model_id} 的名称或下拉选项无效")
        if not isinstance(rs, bool) or power not in ("ice", "phev", "ev"):
            raise ValueError(f"车型 {model_id} 的 RS 标记或动力类型无效")
        catalog.append({"id": model_id, "name": name, "rs": rs, "power": power, "label": label})
    return catalog


async def execute(browser, url, output, args, summary):
    work = []
    if args.scope != "menus":
        errors = []
        page = await open_page(browser, url, errors)
        try:
            # 只观察桥接层发出的原厂枚举，独立核对下拉框和实际页面
            await page.add_init_script("""
                if (window === top) window.addEventListener('message', e => {
                    if (e.origin === location.origin && e.source === document.getElementById('mmi')?.contentWindow
                        && e.data?.type === 'mib3-catalog') window.auditCatalog = e.data.models;
                });
            """)
            await start(page, url)
            models, labels = await page.evaluate("""() => [
                window.auditCatalog,
                Object.fromEntries(Array.from(document.querySelectorAll('#model option'),
                    option => [option.value, option.textContent]))
            ]""")
            catalog = validate_catalog(models, labels)
        finally:
            await page.close()
        ids = {entry["id"] for entry in catalog}
        missing = set(args.model or ()) - ids
        if missing:
            raise ValueError(f"固件未列出车型编号 {sorted(missing)}")
        summary["catalog"] = catalog
        for entry in catalog:
            if not args.model or entry["id"] in args.model:
                work.append({"kind": "matrix", **entry})
    if args.scope != "matrix":
        for scenario, label in [("normal", "燃油"), ("rs", "燃油 RS"), ("ev", "纯电"), ("phev", "插电混动")]:
            work.append({"kind": "menus", "id": scenario, "label": label})

    pending = iter(work)
    done = summary["results"]

    async def worker():
        for job in pending:
            item = {**job, "errors": [], "checks": []}
            await inspect_item(browser, url, output, item, args.max_depth)
            if summary.get("interrupted"):
                return
            (output / f"{item['id']}.json").write_text(
                json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            done.append(item)
            if item["kind"] == "menus" and item["checks"]:
                invalid = sum(check["status"] in FAILURES for check in item["checks"])
                detail = f"{len(item['checks'])} 条路径，{invalid} 条异常，{len(item['errors'])} 条运行错误"
            else:
                detail = f"{item['status']} {item['step']}"
            print(f"[{len(done)}/{len(work)}] {item['label']} {detail}", flush=True)

    await asyncio.gather(*(worker() for _ in range(min(len(work), args.jobs))))


async def run_browser(url, output, args, summary):
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError as error:
        raise ValueError("验收需安装可选依赖，请运行 python -m pip install -r requirements-audit.txt") from error
    async with async_playwright() as playwright:
        try:
            browser = await playwright.chromium.launch(channel=args.browser, headless=True, handle_sigint=False)
            summary["browser_version"] = browser.version
            task = asyncio.create_task(execute(browser, url, output, args, summary))
            try:
                # 先让浏览器结束在途请求，再退出任务，避免遗留未读取的 Playwright 响应
                await asyncio.shield(task)
            except asyncio.CancelledError:
                summary["interrupted"] = True
                await browser.close()
                try:
                    await task
                except Error as error:
                    # 中止可能发生在创建或加载首个页面时，仅忽略本次主动关闭的错误
                    if "Target page, context or browser has been closed" not in str(error):
                        raise
                raise
            finally:
                if browser.is_connected():
                    await browser.close()
        except Error as error:
            raise ValueError(f"浏览器验收失败，{str(error)[:500]}") from error


def run_audit(args):
    if sys.maxsize <= 2**31 - 1:
        raise ValueError("离线 HMI 验收需要 64 位 Python")
    base = Path(__file__).resolve().parents[2] / "output"
    base.mkdir(exist_ok=True)
    if base.resolve() != base:
        raise ValueError("验收输出目录不能是符号链接")
    with local_hmi(args.root, args.slot) as (firmware, url):
        output = Path(mkdtemp(prefix=datetime.now().strftime("audit-%Y%m%d-%H%M%S-"), dir=base))
        (output / "screenshots").mkdir()
        print(f"验收目录 {output}", flush=True)
        summary = {
            "release": firmware.release, "slot": firmware.slot, "browser": args.browser,
            "scope": args.scope, "max_depth": args.max_depth, "results": []
        }
        try:
            asyncio.run(run_browser(url, output, args, summary))
        except KeyboardInterrupt:
            print(f"验收已中止，已完成 {len(summary['results'])} 项，已有记录保留在 {output}", file=sys.stderr)
            return 130
    return write_report(output, summary)
