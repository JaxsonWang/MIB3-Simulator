"""通过回环 HTTP 提供用户固件中的 Web HMI 和本机启动页面"""

import json
import re
import socket
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import unquote

from . import preferences
from .firmware import Firmware

WEB = Path(__file__).with_name("web")
VIEWER = {
    "": WEB / "index.html",
    "_sim/viewer.css": WEB / "viewer.css",
    "_sim/simulation.css": WEB / "simulation.css",
    "_sim/profiles.js": WEB / "profiles.js",
    "_sim/garage.js": WEB / "garage.js",
    "_sim/garage.css": WEB / "garage.css",
    "_sim/phone.js": WEB / "phone.js",
    "_sim/phone.css": WEB / "phone.css",
    "_sim/native-phone.js": WEB / "native-phone.js",
    "_sim/native-phone.css": WEB / "native-phone.css",
    "_sim/drive.js": WEB / "drive.js",
    "_sim/simulation.js": WEB / "simulation.js",
    "_sim/media-tags.js": WEB / "media-tags.js",
    "_sim/media.js": WEB / "media.js",
    "_sim/media.css": WEB / "media.css",
    "_sim/native-media.js": WEB / "native-media.js",
    "_sim/viewer.js": WEB / "viewer.js",
    "_sim/vehicle.js": WEB / "vehicle.js",
    "_sim/cabin.js": WEB / "cabin.js",
    "_sim/maintenance.js": WEB / "maintenance.js",
    "_sim/local-sources.js": WEB / "local-sources.js",
    "_sim/bridge.js": WEB / "bridge.js",
    "_sim/aed.js": WEB / "aed.js",
    "_sim/aed.css": WEB / "aed.css",
    "_sim/aed-icons.png": WEB / "aed-icons.png",
}
# 避免 Windows 文件关联设置把 JavaScript 返回为 text/plain
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".webm": "video/webm",
}
AMBIENT_SVG = "decorators/W640_AmbienteLightingControl/SVG/"
POLICY = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; media-src 'self' blob:; connect-src 'self'; "
    "form-action 'none'; base-uri 'self'; "
)


def prepare_entry(firmware: Firmware) -> bytes:
    """桥接层依赖这一版 GUI 的模块编号，不能只看升级包版本号"""
    try:
        metadata = json.loads(firmware.read("versions.json"))
    except (FileNotFoundError, ValueError, RecursionError) as error:
        raise ValueError("无法从 versions.json 读取 GUI 版本") from error
    revision = metadata.get("gitRevision") if isinstance(metadata, dict) else None
    page = firmware.read("index.html")
    if (
        revision != "39.20-232800"
        or b"<title>UI-Audi</title>" not in page
        or b'src="main.0e9697fe2caa92e9003a.js"' not in page
        or b"</head>" not in page
    ):
        raise ValueError(f"暂不支持此界面构建（GUI {revision!r}），当前适配 Audi GUI 39.20-232800")
    # 仅改内存中的应答，保证桥接层先于原厂的 defer 脚本运行
    scripts = (
        b'<script src="/_sim/vehicle.js"></script>'
        b'<script src="/_sim/cabin.js"></script>'
        b'<script src="/_sim/maintenance.js"></script>'
        b'<script src="/_sim/local-sources.js"></script>'
        b'<script src="/_sim/native-media.js"></script>'
        b'<link rel="stylesheet" href="/_sim/native-phone.css">'
        b'<script src="/_sim/native-phone.js"></script>'
        b'<link rel="stylesheet" href="/_sim/aed.css">'
        b'<script src="/_sim/aed.js"></script>'
        b'<script src="/_sim/bridge.js"></script>'
    )
    return page.replace(b"</head>", scripts + b"</head>", 1)


def media_range(header: str, size: int) -> tuple[int, int]:
    """解析播放器的单段 Range，返回左闭右开区间"""
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header)
    if not match or not any(match.groups()):
        raise ValueError
    first, last = match.groups()
    if first:
        start = int(first)
        end = min(int(last) + 1, size) if last else size
    else:
        start, end = max(size - int(last), 0), size
    if start >= end:
        raise ValueError
    return start, end


class HmiServer(ThreadingHTTPServer):
    # 加载界面分块时浏览器会同时建连，默认 5 个待接收连接无法容纳突发请求
    request_queue_size = 128
    daemon_threads = False

    def __init__(self, firmware: Firmware, port: int, *, preferences_path: Path | None = None):
        self.preferences_path = preferences_path
        self.firmware = firmware
        self.entry = prepare_entry(firmware)
        self._clients = set()
        self._lock = Lock()
        super().__init__(("127.0.0.1", port), HmiHandler)

    def read_resource(self, name: str) -> bytes:
        """按已校验的相对路径读取页面，允许联动服务单独提供旧版 WebView 资源"""
        if name in VIEWER:
            return VIEWER[name].read_bytes()
        if name == "index.html":
            return self.entry
        return self.firmware.read(name)

    def get_request(self):
        connection, address = super().get_request()
        with self._lock:
            self._clients.add(connection)
        return connection, address

    def shutdown_request(self, request):
        with self._lock:
            self._clients.discard(request)
        super().shutdown_request(request)

    def server_close(self):
        # 唤醒等待下一次请求的持久连接，已开始的应答仍可写完，再等待工作线程释放镜像
        with self._lock:
            for connection in self._clients:
                try:
                    connection.shutdown(socket.SHUT_RD)
                except OSError:
                    # 浏览器可能已先断开，工作线程仍负责关闭本端套接字
                    continue
        super().server_close()


class HmiHandler(BaseHTTPRequestHandler):
    server: HmiServer
    protocol_version = "HTTP/1.1"
    timeout = 10

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            # 切换菜单及刷新页面时，浏览器可能在读请求或发送响应的任何阶段关闭连接
            self.close_connection = True

    def log_request(self, code="-", size="-"):
        # 首屏会请求大量资源，正常请求无需逐项输出
        if code == 416:
            self.log_error("HTTP 416")

    def log_error(self, format, *args):
        if args and isinstance(args[0], TimeoutError):
            # 浏览器在本机复用连接，空闲超时由标准库结束本轮会话
            return
        path = getattr(self, "path", "").partition("?")[0]
        print(f"{(format % args)[:160]!r} {path[:200]!r}", file=sys.stderr)

    def _valid_host(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        return host == f"127.0.0.1:{port}" or (port == 80 and host == "127.0.0.1")

    def _garage_reply(self, code, doc):
        body = json.dumps(doc, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        if self.command == "POST":
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _garage(self):
        port = self.server.server_port
        host = "127.0.0.1" if port == 80 else f"127.0.0.1:{port}"
        origin = self.headers.get("Origin")
        write = self.command == "POST"
        foreign = self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")
        if foreign or ((write or origin) and origin != "http://" + host):
            return self._garage_reply(403, {"error": "只接受本机模拟器页面的请求"})
        path = self.server.preferences_path
        try:
            if not write:
                return self._garage_reply(200, preferences.read(path))
            if path is None:
                return self._garage_reply(403, {"error": "验收模式不保存档案"})
            if self.headers.get_content_type() != "application/json":
                return self._garage_reply(415, {"error": "请使用 JSON 格式"})
            lengths = self.headers.get_all("Content-Length", [])
            if ("Transfer-Encoding" in self.headers or len(lengths) != 1
                    or not re.fullmatch("[0-9]{1,10}", lengths[0])):
                return self._garage_reply(400, {"error": "请求长度无效"})
            size = int(lengths[0])
            if size > preferences.LIMIT:
                return self._garage_reply(413, {"error": "车辆档案超过 64 KiB"})
            body = self.rfile.read(size)
            if len(body) != size:
                return self._garage_reply(400, {"error": "档案未完整接收"})
            result = preferences.save(path, preferences.decode(body))
        except preferences.Conflict as error:
            return self._garage_reply(409, {"error": str(error)})
        except ValueError as error:
            return self._garage_reply(400, {"error": str(error)})
        except OSError as error:
            self.log_error("档案读写失败 (%s)", type(error).__name__)
            return self._garage_reply(500, {"error": "无法读写本地车辆档案"})
        return self._garage_reply(200, result)

    def do_POST(self):
        if not self._valid_host():
            return self.send_error(403)
        if self.path != "/_sim/garage.json":
            return self.send_error(404)
        self._garage()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        port = self.server.server_port
        if not self._valid_host():
            return self.send_error(403)
        if self.path == "/_sim/garage.json":
            return self._garage()
        raw_path = self.path.partition("?")[0]
        # 4420 帮助弹窗的关闭图标多拼接了一个斜杠，仅校正该原厂请求
        if raw_path == "/icons//titelline/E9F6_navigation_cancel.webp":
            raw_path = "/icons/titelline/E9F6_navigation_cancel.webp"
        name = unquote(raw_path[1:])
        if (
            not raw_path.startswith("/")
            or any(c in name for c in ("\0", "\\", ":"))
            or (name and any(part in {"", ".", ".."} for part in name.split("/")))
        ):
            return self.send_error(400)

        compressed = name.startswith(("i18n/eight-inch/", "i18n/ten-inch/")) and name.endswith(".json")
        try:
            body = self.server.read_resource(name + ".gz" if compressed else name)
        except FileNotFoundError:
            return self.send_error(404)
        except (ValueError, OSError) as error:
            print(f"读取界面资源失败，{error!r}", file=sys.stderr)
            return self.send_error(500)

        suffix = Path(name).suffix if name else ".html"
        size = len(body)
        start, end = 0, size
        partial = suffix == ".webm" and "Range" in self.headers
        if partial:
            try:
                start, end = media_range(self.headers["Range"], size)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        self.send_response(206 if partial else 200)
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end - 1}/{size}")
        if suffix == ".webm":
            self.send_header("Accept-Ranges", "bytes")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", CONTENT_TYPES.get(suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(end - start))
        self.send_header("Cache-Control", "no-store")
        if suffix == ".svg":
            policy = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
            if name.startswith(AMBIENT_SVG):
                # 原厂氛围灯 SVG 将车内底图及照明图层作为内嵌 PNG 保存
                policy += "; img-src data:"
        elif name == "index.html":
            # 原厂氛围灯页以 object 嵌入同源 SVG，并在父页操作图层
            source = f"http://127.0.0.1:{port}/{AMBIENT_SVG}"
            policy = POLICY + f"object-src {source}; frame-ancestors 'self'"
        else:
            policy = POLICY + "object-src 'none'; frame-ancestors 'none'"
        self.send_header("Content-Security-Policy", policy)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(memoryview(body)[start:end])


def choose_directory() -> Path | None:
    """无路径时使用系统目录选择框，取消即结束本次启动"""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as error:
        raise ValueError("当前 Python 缺少 Tk，请在 mib3.py hmi 后指定升级包目录") from error
    try:
        window = tk.Tk()
        try:
            window.withdraw()
            # macOS 会将选择框附着到指定的父窗口，隐藏窗口的位置可能在屏幕外
            parent = None if sys.platform == "darwin" else window
            path = filedialog.askdirectory(
                parent=parent, title="选择包含 Data 和 Meta 的升级包目录", mustexist=True
            )
        finally:
            window.destroy()
    except tk.TclError as error:
        raise ValueError(f"无法打开目录选择框，请在 mib3.py hmi 后指定升级包目录，{error}") from error
    return Path(path) if path else None


def run_hmi(root: Path | None, slot: str | None, port: int, open_browser: bool, *, aed: bool = False) -> None:
    """只读打开一份用户固件，进程退出时释放 HTTP 端口和镜像句柄"""
    # IVI 镜像可能超过 2 GiB，32 位解释器无法完整映射
    if sys.maxsize <= 2**31 - 1:
        raise ValueError("离线 HMI 需要 64 位 Python，请改用 64 位 Python 3.10 或更高版本")
    if not 0 <= port <= 65535:
        raise ValueError("端口必须在 0 至 65535 之间，0 表示自动选择")
    if root is None:
        root = choose_directory()
        if root is None:
            return
    print("正在读取升级包中的 HMI 资源目录…", flush=True)
    with Firmware(root, slot) as firmware:
        print(f"组件版本 {firmware.release}，槽位 {firmware.slot}，共 {firmware.count} 个文件", flush=True)
        with HmiServer(firmware, port, preferences_path=preferences.preferences_path()) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            if aed:
                url += "?aed=1"
            print(f"离线 HMI 已就绪，按 Ctrl+C 退出\n{url}", flush=True)
            if open_browser and not webbrowser.open_new_tab(url):
                print("无法自动打开浏览器，请复制上方地址到 Chrome 或 Edge", file=sys.stderr)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\n已停止离线 HMI")
