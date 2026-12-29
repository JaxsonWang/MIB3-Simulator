"""Run the 4420 offline Web HMI inside a network-restricted ARM64 QEMU guest."""
import argparse
import gzip
import hashlib
import http.client
import shutil
import socket
import os
import time
import urllib.request
import webbrowser
from hmi import preferences
import json
from pathlib import Path
import subprocess
import tarfile
from hmi.firmware import Firmware, _select
from hmi.server import prepare_entry

BASE = Path(__file__).resolve().parent
CACHE = BASE / ".tools" / "vm"
INIT = b"""#!/bin/sh
set -e
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t sysfs sysfs /sys
/bin/busybox mount -t devtmpfs devtmpfs /dev
/bin/busybox modprobe virtio_mmio
/bin/busybox modprobe virtio_blk
/bin/busybox modprobe virtio_net
/bin/busybox ip link set lo up
/bin/busybox ip addr add 10.0.2.15/24 dev eth0
/bin/busybox ip link set eth0 up
/bin/busybox mkdir -p /tmp
cd /app
exec /usr/bin/python3 -Bu guest.py
"""
GUEST = b"""
import json, os, platform
from pathlib import Path
from hmi.server import HmiServer

class Assets:
    def __init__(self):
        self.index = json.loads(Path("index.json").read_bytes())
        self.fds = [os.open("/dev/vda", os.O_RDONLY), os.open("/dev/vdb", os.O_RDONLY)]
    def read(self, name):
        if name not in self.index:
            raise FileNotFoundError(name)
        disk, spans = self.index[name]
        return b"".join(os.pread(self.fds[disk], end-start, start) for start,end in spans)

class GuestServer(HmiServer):
    def server_bind(self):
        self.server_address = ("10.0.2.15", self.server_address[1])
        super().server_bind()

assets = Assets()
with GuestServer(assets, int(Path("port").read_text()), preferences_path=Path("/tmp/garage.json")) as http:
    print("MMI_READY", platform.machine(), platform.release(), len(assets.index), http.server_port)
    http.serve_forever()
"""


class Archive:
    def __init__(self):
        self.data = bytearray()
        self.names = set()

    def put(self, name, data=b"", mode=0o100644):
        if name in self.names:
            return
        if "/" in name:
            self.put(name.rsplit("/", 1)[0], mode=0o40755)
        self.names.add(name)
        raw = name.encode() + b"\0"
        fields = [len(self.names), mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(raw), 0]
        self.data.extend(("070701" + "".join(f"{x:08x}" for x in fields)).encode())
        for part in (raw, data):
            self.data.extend(part)
            self.data.extend(bytes(-len(self.data) % 4))

    def finish(self):
        self.put("TRAILER!!!", mode=0)
        self.data.extend(bytes(-len(self.data) % 512))
        return gzip.compress(self.data, compresslevel=1, mtime=0)


def dependencies():
    manifest = json.loads((BASE / "vm_packages.json").read_text(encoding="utf8"))
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, digest in manifest.items():
        path = CACHE / name
        if not path.is_file():
            sub = "main/aarch64/" if name.endswith(".apk") else "releases/aarch64/netboot/"
            tmp = path.with_suffix(".download")
            for mirror in ("mirrors.tuna.tsinghua.edu.cn", "dl-cdn.alpinelinux.org"):
                url = f"https://{mirror}/alpine/v3.22/{sub}{name}"
                cmd = ["curl.exe" if os.name == "nt" else "curl"]
                if os.name == "nt":
                    cmd.append("--ssl-revoke-best-effort")
                res = subprocess.run([*cmd, "-fsSL", "--max-time", "60", url, "-o", tmp])
                if not res.returncode and hashlib.sha256(tmp.read_bytes()).hexdigest() == digest:
                    tmp.replace(path)
                    break
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"ARM64 组件缺失或校验失败 {name}")
    return [CACHE / name for name in manifest if name.endswith(".apk")]


def runtime(packages):
    arc = Archive()
    for pkg in packages:
        with tarfile.open(pkg) as tar:
            for item in tar:
                if not item.name.startswith(("usr/bin/python", "usr/lib/", "lib/")):
                    continue
                if item.issym():
                    arc.put(item.name, item.linkname.encode(), 0o120777)
                elif item.isfile():
                    arc.put(item.name, tar.extractfile(item).read(), 0o100000 | (item.mode & 0o755))
    return arc.finish()


def parse_garage(data):
    empty = {"version": 1, "revision": 0, "active": "", "profiles": []}
    return empty if json.loads(data) == empty else preferences.decode(data)


def launch(root, slot="11", port=4420, open_browser=True, aed=False):
    if not 1024 <= port <= 65535:
        raise ValueError("请选择 1024–65535 的本机端口")
    url = f"http://127.0.0.1:{port}/"
    display_url = url + ("?aed=1" if aed else "")
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    profile = BASE / ".local" / f"garage-{port}.json"
    profile.parent.mkdir(exist_ok=True)
    with socket.socket() as guard:
        try:
            guard.bind(("127.0.0.1", port))
        except OSError:
            try:
                with local.open(url + "_sim/garage.json", timeout=3) as response:
                    parse_garage(response.read(preferences.LIMIT + 1))
            except (OSError, ValueError, http.client.HTTPException):
                pass
            else:
                print(f"已在运行，沿用现有 MMI 配置 {url}")
                if open_browser:
                    webbrowser.open(display_url)
                return 0
            print(f"端口 {port} 已被占用，请检查已启动的虚拟机")
            return 1
    _, _, app, ui = _select(root, slot)
    packages = dependencies()
    with Firmware(root, slot) as fw:
        prepare_entry(fw)
        main = fw._files["index.html"].image
        index = {key: (int(file.image is not main), file.spans) for key, file in fw._files.items()}
        print(f"{fw.release} slot {fw.slot} / {fw.count}", flush=True)
    arc = Archive()
    arc.put("mmi-init", INIT, 0o100755)
    arc.put("app/guest.py", GUEST)
    arc.put("app/index.json", json.dumps(index).encode())
    arc.put("app/port", str(port).encode())
    if profile.exists():
        arc.put("tmp/garage.json", json.dumps(preferences.decode(profile.read_bytes())).encode())
    for path in (BASE / "hmi").rglob("*"):
        if path.is_file() and path.suffix in (".py", ".js", ".html", ".css", ".png") and "audit" not in path.parts:
            data = path.read_bytes()
            if path.name == "bridge.js":
                data += (BASE / "vm_transition.js").read_bytes()
            arc.put("app/" + path.relative_to(BASE).as_posix(), data)
    initrd = CACHE / f"boot-{port}.gz"
    initrd.write_bytes((CACHE/"initramfs-virt").read_bytes() + runtime(packages) + arc.finish())
    qemu = Path(r"D:\Tools\QEMU-MSYS2\msys64\ucrt64\bin\qemu-system-aarch64.exe")
    if not qemu.is_file():
        found = shutil.which("qemu-system-aarch64.exe" if os.name == "nt" else "qemu-system-aarch64")
        if not found:
            raise FileNotFoundError("找不到 QEMU ARM64")
        qemu = Path(found)
    args = [qemu, "-machine", "virt", "-cpu", "cortex-a72", "-m", "768", "-smp", "2",
            "-display", "none", "-nodefaults", "-no-reboot", "-serial", "stdio",
            "-kernel", CACHE/"vmlinuz-virt", "-initrd", initrd,
            "-append", "console=ttyAMA0 rdinit=/mmi-init panic=1 loglevel=4",
            "-netdev", f"user,id=local,restrict=on,hostfwd=tcp:127.0.0.1:{port}-:{port}",
            "-device", "virtio-net-device,netdev=local"]
    for i, path in enumerate((app, ui)):
        args.extend(["-drive", f"if=none,id=d{i},format=raw,readonly=on,file={str(path).replace(',',',,')}",
                     "-device", f"virtio-blk-device,drive=d{i},bus=virtio-mmio-bus.{i}"])
    stop = profile.with_name(f"stop-{port}")
    stop.unlink(missing_ok=True)
    with subprocess.Popen(args) as proc:
        try:
            last = None
            ready = False
            while proc.poll() is None:
                try:
                    with local.open(url + "_sim/garage.json", timeout=2) as response:
                        data = response.read(preferences.LIMIT + 1)
                    if data != last:
                        doc = parse_garage(data)
                        if doc["profiles"]:
                            temp = profile.with_suffix(".tmp")
                            temp.write_bytes(data)
                            os.replace(temp, profile)
                        last = data
                    if not ready:
                        print(f"ARM64 MMI {url}", flush=True)
                        ready = True
                        if open_browser:
                            webbrowser.open(display_url)
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    if ready:
                        print(f"车辆档案尚未同步 {exc}", flush=True)
                if stop.exists():
                    stop.unlink()
                    return 0
                time.sleep(2 if ready else 0.5)
            return proc.returncode
        except KeyboardInterrupt:
            return 0
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--slot", default="11")
    parser.add_argument("--port", default=4420, type=int)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--aed", action="store_true", help="打开 AED 应用页")
    opts = parser.parse_args()
    raise SystemExit(launch(opts.root, opts.slot, opts.port, not opts.no_browser, opts.aed))
