# -*- coding: utf-8 -*-
"""NCM Unlocker — 本地应用入口。

启动本地 HTTP 服务（纯离线，不联网），然后：
  - 若安装了 pywebview → 打开原生桌面窗口
  - 否则 → 打开默认浏览器
所有解密在本地完成，文件不出机器。
"""
import http.server
import json
import os
import socket
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
import webbrowser
from urllib.parse import urlparse, parse_qs

LOCK_FILE = os.path.join(tempfile.gettempdir(), "ncm-unlocker.lock")

if getattr(sys, "frozen", False):
    # PyInstaller 单体 exe：资源解压到临时目录 _MEIPASS
    HERE = sys._MEIPASS
    APP_DIR = os.path.dirname(sys.executable)   # exe 所在目录
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = HERE
WEB = os.path.join(HERE, "web")
APP_TITLE = "NCM Unlocker · 网易云音频解密转换"
FIXED_PORT = int(os.environ.get("NCM_PORT", "8765"))
HEALTH_MARKER = "ncm-unlocker"

sys.path.insert(0, HERE)
import core  # noqa: E402

FFMPEG_PATH = core.find_ffmpeg()


def _log(msg):
    """窗口化模式下 sys.stdout 可能为 None，安全输出"""
    try:
        if sys.stdout:
            print(msg)
    except Exception:
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "NCMUnlocker/1.0"

    def log_message(self, fmt, *args):  # 静默访问日志
        pass

    # ---------- 工具 ----------
    def _send(self, code, body: bytes, ctype="application/octet-stream", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    # ---------- 路由 ----------
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            return self._json(200, {"ok": True, "app": HEALTH_MARKER})
        if path == "/api/info":
            ffmpeg_ver = core.ffmpeg_version(FFMPEG_PATH) if FFMPEG_PATH else None
            return self._json(200, {
                "ffmpeg": bool(FFMPEG_PATH),
                "ffmpeg_version": ffmpeg_ver,
                "default_dir": core.default_output_dir(),
                "formats": [
                    {"id": "original", "label": "原格式（零损耗直通）", "lossy": False},
                    {"id": "mp3", "label": "MP3 · 320kbps", "lossy": True},
                    {"id": "flac", "label": "FLAC · 无损", "lossy": False},
                    {"id": "wav", "label": "WAV · 无损", "lossy": False},
                    {"id": "m4a", "label": "M4A · AAC 320kbps", "lossy": True},
                    {"id": "ogg", "label": "OGG · Vorbis", "lossy": True},
                ],
            })
        return self._static(path)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/pick_dir":
            p = core.pick_folder_dialog()
            return self._json(200, {"path": p})
        if path != "/api/decrypt":
            return self._json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                return self._json(400, {"error": "空文件"})
            if length > 500 * 1024 * 1024:
                return self._json(413, {"error": "文件过大（>500MB）"})
            qs = parse_qs(urlparse(self.path).query)
            target = qs.get("target", ["original"])[0]
            name = urllib.parse.unquote(qs.get("name", ["audio"])[0])
            outdir = urllib.parse.unquote(qs.get("outdir", [""])[0])
            overwrite = qs.get("overwrite", ["0"])[0] == "1"
            if not outdir:
                return self._json(400, {"error": "未指定输出目录"})
            outdir = os.path.abspath(outdir)
            if not os.path.isdir(outdir):
                try:
                    os.makedirs(outdir, exist_ok=True)
                except OSError as e:
                    return self._json(400, {"error": f"输出目录不可用: {e}"})
            data = self.rfile.read(length)
            out, src_fmt, ext = core.process_file(data, target, FFMPEG_PATH)
            base = os.path.splitext(core.safe_output_name(name))[0] or "audio"
            dest = _unique_path(os.path.join(outdir, f"{base}.{ext}"), overwrite)
            try:
                with open(dest, "wb") as f:
                    f.write(out)
            except OSError as e:
                return self._json(400, {"error": f"写入失败: {e}"})
            return self._json(200, {
                "ok": True,
                "name": os.path.basename(dest),
                "path": dest,
                "size": len(out),
                "src_fmt": src_fmt,
            })
        except core.NcmError as e:
            return self._json(422, {"error": str(e)})
        except Exception as e:
            return self._json(500, {"error": f"内部错误: {e}"})

    def _static(self, path):
        if path == "/" or path == "":
            path = "/index.html"
        fp = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
        if not fp.startswith(WEB) or not os.path.isfile(fp):
            return self._send(404, b"not found", "text/plain")
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".ico": "image/x-icon",
            ".woff2": "font/woff2",
        }.get(os.path.splitext(fp)[1], "application/octet-stream")
        with open(fp, "rb") as f:
            return self._send(200, f.read(), ctype)


def _port_alive(port):
    """检查端口上是否已有本应用实例"""
    try:
        req = urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
        return json.loads(req.read()).get("app") == HEALTH_MARKER
    except Exception:
        return False


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _unique_path(path: str, overwrite: bool) -> str:
    """重名处理：覆盖模式直接覆盖；否则追加 (n)"""
    if overwrite or not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    for i in range(1, 1000):
        cand = f"{base} ({i}){ext}"
        if not os.path.exists(cand):
            return cand
    import time
    return f"{base} ({int(time.time())}){ext}"


def _can_bind(port):
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def _existing_instance():
    """读锁文件找已运行实例的端口，健康检查确认存活"""
    try:
        with open(LOCK_FILE, "r") as f:
            port = int(f.read().strip())
    except Exception:
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            if json.loads(r.read()).get("app") == HEALTH_MARKER:
                return port
    except Exception:
        pass
    return None


def main():
    # 单实例复用：已有实例 → 直接开窗口/浏览器
    # （NCM_NO_REUSE=1 跳过复用检查，供测试/多开隔离）
    existing = None if os.environ.get("NCM_NO_REUSE") else _existing_instance()
    if existing is not None:
        url = f"http://127.0.0.1:{existing}"
        _log(f"[NCM Unlocker] 已有实例运行: {url}")
        if not os.environ.get("NCM_NO_UI"):
            _open_ui(url)
        return
    # 端口选择：固定端口可绑定就用它；被其他程序占用则随机端口（绝不崩溃）
    port = FIXED_PORT if _can_bind(FIXED_PORT) else _free_port()
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
    server.daemon_threads = True
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    # 写锁文件供下次启动复用
    try:
        with open(LOCK_FILE, "w") as f:
            f.write(str(port))
    except Exception:
        pass
    url = f"http://127.0.0.1:{port}"
    _log(f"[NCM Unlocker] 服务已启动: {url}")
    _log(f"[NCM Unlocker] ffmpeg: {FFMPEG_PATH or '未找到（仅支持原格式直通）'}")
    if os.environ.get("NCM_NO_UI"):
        _log("[NCM Unlocker] NCM_NO_UI=1，仅服务常驻（Ctrl+C 退出）")
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return
    _open_ui(url)
    # 用户已结束交互 → 关闭服务并退出进程（杜绝后台残留占用 exe）
    _log("[NCM Unlocker] 退出")
    try:
        server.shutdown()
    except Exception:
        pass
    # 清理自己的锁文件（仅当内容是本实例端口）
    try:
        if open(LOCK_FILE).read().strip() == str(port):
            os.unlink(LOCK_FILE)
    except Exception:
        pass
    os._exit(0)


def _open_ui(url):
    """阻塞直到用户结束交互：
    原生窗口模式 → 窗口关闭即返回；浏览器模式 → 提示窗关闭即返回。
    返回后调用方应关闭服务并退出进程（绝不后台残留）。"""
    try:
        import webview
        webview.create_window(
            APP_TITLE, url,
            width=1280, height=880, min_size=(980, 640),
            resizable=True, text_select=False,
            background_color="#0d0f14",
        )
        webview.start()
        return
    except Exception as e:
        _log(f"[NCM Unlocker] pywebview 不可用({e.__class__.__name__})，使用浏览器")
    webbrowser.open(url)
    # 浏览器模式：弹一个提示窗，关闭它即退出服务
    try:
        import tkinter as tk
        root = tk.Tk()
        root.title(APP_TITLE)
        root.geometry("420x180")
        root.configure(bg="#12141c")
        root.resizable(False, False)
        tk.Label(root, text="NCM Unlocker 服务运行中", fg="#e9ebf1", bg="#12141c",
                 font=("Microsoft YaHei UI", 13, "bold")).pack(pady=(28, 8))
        tk.Label(root, text=f"页面已在浏览器打开：{url}\n关闭本窗口即退出程序",
                 fg="#8b92a6", bg="#12141c", font=("Microsoft YaHei UI", 9),
                 justify="center").pack()
        tk.Button(root, text="退出", command=root.destroy,
                  bg="#ff4757", fg="white", relief="flat",
                  font=("Microsoft YaHei UI", 9, "bold"),
                  padx=18, pady=4).pack(pady=16)
        root.mainloop()
        return
    except Exception:
        pass
    # 无 tkinter 兑底：常驻直到 Ctrl+C
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()