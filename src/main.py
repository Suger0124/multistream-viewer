#!/usr/bin/env python3
"""
MultiStream Viewer - Desktop Application Entry Point
- Reuses an existing running instance if present
- Auto-detects Chrome / Microsoft Edge / Brave across standard paths & Windows Registry
- Launches an isolated zero-extension app window (--user-data-dir + --app)
- Auto-exits cleanly once all viewer windows are closed (no lingering background process)
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser

# Support running both from repo root (`python src/main.py`) and from PyInstaller bundle
if getattr(sys, "frozen", False):
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
else:
    _src_dir = os.path.dirname(os.path.abspath(__file__))
    if _src_dir not in sys.path:
        sys.path.insert(0, _src_dir)

import server as srv


PREFERRED_PORT = int(os.environ.get("VIEWER_PORT", "3456"))


_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_app_data_dir() -> str:
    """Return a writable persistent user data directory (with safe fallback if portable dir is read-only)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        exe_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    candidates = []
    if os.path.exists(os.path.join(exe_dir, "portable.txt")):
        candidates.append(os.path.join(exe_dir, "data"))
    local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    candidates.append(os.path.join(local_app, "MultiStreamViewer"))
    candidates.append(os.path.join(tempfile.gettempdir(), "MultiStreamViewer"))

    for data_dir in candidates:
        try:
            os.makedirs(data_dir, exist_ok=True)
            probe = os.path.join(data_dir, ".write_test")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("1")
            os.remove(probe)
            return data_dir
        except OSError:
            continue
    return candidates[-1]


def check_existing_server(port: int) -> bool:
    """Probe loopback server directly (bypassing any system HTTP/VPN proxy)."""
    try:
        with _LOOPBACK_OPENER.open(f"http://127.0.0.1:{port}/api/health", timeout=0.6) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(data.get("ok") and data.get("app") == srv.APP_ID)
    except Exception:
        pass
    return False


def find_running_port(runtime_file: str) -> int | None:
    checked = set()
    if os.path.isfile(runtime_file):
        try:
            with open(runtime_file, "r", encoding="utf-8") as f:
                info = json.load(f)
            p = int(info.get("port", 0))
            if p > 0:
                checked.add(p)
                if check_existing_server(p):
                    return p
        except Exception:
            pass
    if PREFERRED_PORT not in checked and check_existing_server(PREFERRED_PORT):
        return PREFERRED_PORT
    return None


def _reg_app_path(exe_name: str) -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg
        subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, subkey) as k:
                    val, _ = winreg.QueryValueEx(k, "")
                    if val and os.path.isfile(val):
                        return val
            except OSError:
                pass
    except Exception:
        pass
    return None


def find_chromium_browser() -> str | None:
    """Locate Chrome, Edge, Brave, Vivaldi, or Chromium on Windows without hardcoded user paths."""
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local_app = os.environ.get("LOCALAPPDATA", "")

    candidates = [
        os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
        os.path.join(local_app, "Google", "Chrome", "Application", "chrome.exe"),
        _reg_app_path("chrome.exe"),
        os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(local_app, "Microsoft", "Edge", "Application", "msedge.exe"),
        _reg_app_path("msedge.exe"),
        os.path.join(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        os.path.join(pf86, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        os.path.join(local_app, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        _reg_app_path("brave.exe"),
        os.path.join(local_app, "Vivaldi", "Application", "vivaldi.exe"),
        os.path.join(pf, "Vivaldi", "Application", "vivaldi.exe"),
        _reg_app_path("vivaldi.exe"),
        os.path.join(local_app, "Chromium", "Application", "chrome.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def enable_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass
    except Exception:
        pass


def get_initial_window_size() -> tuple[int, int]:
    """Compute a sensible default window size clamped to the user's primary monitor work area."""
    w, h = 1600, 920
    if sys.platform != "win32":
        return w, h
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        rect = wintypes.RECT()
        SPI_GETWORKAREA = 0x0030
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            work_w = max(640, rect.right - rect.left)
            work_h = max(480, rect.bottom - rect.top)
            dpi = 96
            if hasattr(user32, "GetDpiForSystem"):
                dpi = int(user32.GetDpiForSystem() or 96)
            else:
                hdc = user32.GetDC(None)
                if hdc:
                    try:
                        dpi = int(gdi32.GetDeviceCaps(hdc, 88) or 96)  # LOGPIXELSX
                    finally:
                        user32.ReleaseDC(None, hdc)
            scale = max(1.0, dpi / 96.0)
            dip_w = int(work_w / scale)
            dip_h = int(work_h / scale)
            w = min(1600, max(960, dip_w - 40)) if dip_w >= 1000 else max(640, dip_w - 16)
            h = min(920, max(600, dip_h - 40)) if dip_h >= 640 else max(480, dip_h - 16)
    except Exception:
        pass
    return w, h


def show_error_dialog(message: str):
    """Display a native Windows error dialog when running windowed (no console)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, "MultiStream Viewer", 0x10)
    except Exception:
        pass


_HELD_ICONS = []


def start_high_dpi_taskbar_icon_watcher():
    """Keep crisp monitor-DPI HICONs applied via WM_SETICON so Chrome --app mode never shows upscaled 16px favicons on the taskbar."""
    if sys.platform != "win32":
        return
    ico_path = os.path.join(srv.PUBLIC_DIR, "favicon.ico")
    if not os.path.isfile(ico_path):
        return

    def _worker():
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            comctl32 = ctypes.windll.comctl32

            # Enable Per-Monitor V2 DPI awareness so window DPI & icon metrics are exact on 4K/HiDPI setups
            try:
                user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                try:
                    user32.SetProcessDPIAware()
                except Exception:
                    pass

            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            WM_GETICON = 0x007F
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1
            SM_CXICON = 11
            SM_CYICON = 12
            SM_CXSMICON = 49
            SM_CYSMICON = 50
            SMTO_ABORTIFHUNG = 0x0002

            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsWindowVisible.restype = wintypes.BOOL
            user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            user32.GetWindowTextLengthW.restype = ctypes.c_int
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int
            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                ctypes.c_int, ctypes.c_int, wintypes.UINT,
            ]
            user32.LoadImageW.restype = ctypes.c_void_p
            user32.SendMessageTimeoutW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
            ]
            user32.SendMessageTimeoutW.restype = ctypes.c_void_p
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            user32.GetWindowThreadProcessId.restype = wintypes.DWORD
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetClassNameW.restype = ctypes.c_int

            has_scale_down = hasattr(comctl32, "LoadIconWithScaleDown")
            if has_scale_down:
                comctl32.LoadIconWithScaleDown.argtypes = [
                    wintypes.HINSTANCE, wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int,
                    ctypes.POINTER(ctypes.c_void_p),
                ]
                comctl32.LoadIconWithScaleDown.restype = ctypes.c_long

            has_dpi_funcs = hasattr(user32, "GetDpiForWindow") and hasattr(user32, "GetSystemMetricsForDpi")
            if has_dpi_funcs:
                user32.GetDpiForWindow.argtypes = [wintypes.HWND]
                user32.GetDpiForWindow.restype = wintypes.UINT
                user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wintypes.UINT]
                user32.GetSystemMetricsForDpi.restype = ctypes.c_int

            def load_exact_icon(w: int, h: int) -> int:
                if has_scale_down:
                    out = ctypes.c_void_p(0)
                    hr = comctl32.LoadIconWithScaleDown(None, ico_path, w, h, ctypes.byref(out))
                    if hr == 0 and out.value:
                        return int(out.value)
                h_icon = user32.LoadImageW(None, ico_path, IMAGE_ICON, w, h, LR_LOADFROMFILE)
                return int(h_icon or 0)

            dpi_icon_cache: dict[int, tuple[int, int]] = {}

            def get_icons_for_hwnd(hwnd: int) -> tuple[int, int]:
                dpi = 96
                if has_dpi_funcs:
                    try:
                        dpi = int(user32.GetDpiForWindow(hwnd) or 96)
                    except Exception:
                        dpi = 96
                cached = dpi_icon_cache.get(dpi)
                if cached is not None:
                    return cached
                if has_dpi_funcs:
                    big_w = max(32, int(user32.GetSystemMetricsForDpi(SM_CXICON, dpi) or 48))
                    big_h = max(32, int(user32.GetSystemMetricsForDpi(SM_CYICON, dpi) or 48))
                    sm_w = max(16, int(user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi) or 24))
                    sm_h = max(16, int(user32.GetSystemMetricsForDpi(SM_CYSMICON, dpi) or 24))
                else:
                    big_w = max(32, int(user32.GetSystemMetrics(SM_CXICON) or 48))
                    big_h = max(32, int(user32.GetSystemMetrics(SM_CYICON) or 48))
                    sm_w = max(16, int(user32.GetSystemMetrics(SM_CXSMICON) or 24))
                    sm_h = max(16, int(user32.GetSystemMetrics(SM_CYSMICON) or 24))
                h_big = load_exact_icon(big_w, big_h)
                h_small = load_exact_icon(sm_w, sm_h)
                _HELD_ICONS.extend([h for h in (h_big, h_small) if h])
                dpi_icon_cache[dpi] = (h_big, h_small)
                return h_big, h_small

            WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            known_app_pids: set[int] = set()
            cls_buf = ctypes.create_unicode_buffer(64)

            def sync_once():
                targets = []

                def _cb(hwnd, _lparam):
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    clen = user32.GetClassNameW(hwnd, cls_buf, 64)
                    if clen <= 0 or cls_buf.value != "Chrome_WidgetWin_1":
                        return True
                    pid = wintypes.DWORD(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    pid_val = int(pid.value)

                    n = user32.GetWindowTextLengthW(hwnd)
                    if 0 < n < 260:
                        buf = ctypes.create_unicode_buffer(n + 1)
                        user32.GetWindowTextW(hwnd, buf, n + 1)
                        title = buf.value
                        if title == "MultiStream Viewer" or title == "MultiStream" or title.startswith("MultiStream Viewer"):
                            if pid_val:
                                known_app_pids.add(pid_val)
                            targets.append(hwnd)
                            return True
                    if pid_val and pid_val in known_app_pids:
                        targets.append(hwnd)
                    return True

                user32.EnumWindows(WNDENUMPROC(_cb), 0)
                res = ctypes.c_size_t(0)
                for hwnd in targets:
                    h_big, h_small = get_icons_for_hwnd(hwnd)
                    if h_big:
                        cur = ctypes.c_size_t(0)
                        ok = user32.SendMessageTimeoutW(hwnd, WM_GETICON, ICON_BIG, 0, SMTO_ABORTIFHUNG, 250, ctypes.byref(cur))
                        if not ok or cur.value != h_big:
                            user32.SendMessageTimeoutW(hwnd, WM_SETICON, ICON_BIG, h_big, SMTO_ABORTIFHUNG, 500, ctypes.byref(res))
                    if h_small:
                        cur = ctypes.c_size_t(0)
                        ok = user32.SendMessageTimeoutW(hwnd, WM_GETICON, ICON_SMALL, 0, SMTO_ABORTIFHUNG, 250, ctypes.byref(cur))
                        if not ok or cur.value != h_small:
                            user32.SendMessageTimeoutW(hwnd, WM_SETICON, ICON_SMALL, h_small, SMTO_ABORTIFHUNG, 500, ctypes.byref(res))

            # Fast initial passes to override Chromium's 16-dip favicon right after window creation,
            # then lightweight periodic checks so reloads, DPI monitor switches, and pop-outs stay sharp.
            for delay in (0.6, 0.8, 1.0, 1.5, 2.0):
                if srv.LIFECYCLE.shutdown_event.wait(delay):
                    return
                sync_once()
            while not srv.LIFECYCLE.shutdown_event.wait(3.0):
                sync_once()
        except Exception:
            pass

    threading.Thread(target=_worker, name="icon-hi-dpi", daemon=True).start()


def launch_browser_window(port: int, profile_dir: str):
    url = f"http://localhost:{port}"
    browser = find_chromium_browser()
    if browser:
        os.makedirs(profile_dir, exist_ok=True)
        win_w, win_h = get_initial_window_size()
        args = [
            browser,
            f"--user-data-dir={profile_dir}",
            f"--app={url}",
            f"--window-size={win_w},{win_h}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-sync",
        ]
        creationflags = 0x00000008 if sys.platform == "win32" else 0  # DETACHED_PROCESS
        try:
            subprocess.Popen(args, creationflags=creationflags, close_fds=True)
            return
        except OSError:
            pass
    webbrowser.open(url)


def main():
    enable_dpi_awareness()
    no_browser = "--server-only" in sys.argv
    no_autoshutdown = "--no-autoshutdown" in sys.argv or os.environ.get("NO_AUTOSHUTDOWN") == "1"

    data_dir = get_app_data_dir()
    srv.set_data_dir(data_dir)
    profile_dir = os.path.join(data_dir, "browser-profile")
    runtime_file = os.path.join(data_dir, "runtime.json")

    # 1. Reuse existing running instance if already active
    existing_port = find_running_port(runtime_file)
    if existing_port is not None:
        if not no_browser:
            launch_browser_window(existing_port, profile_dir)
        return

    # 2. Start local HTTP + SSE server
    port, servers = srv.start_servers(PREFERRED_PORT)

    try:
        with open(runtime_file, "w", encoding="utf-8") as f:
            json.dump({"app": srv.APP_ID, "port": port, "pid": os.getpid()}, f)
    except OSError:
        pass

    if not no_browser:
        launch_browser_window(port, profile_dir)
        start_high_dpi_taskbar_icon_watcher()

    # 3. Wait until all viewer windows close (or Ctrl+C in dev mode)
    try:
        while True:
            time.sleep(1.0)
            if not no_autoshutdown and srv.LIFECYCLE.should_shutdown(idle_grace=8.0, startup_grace=45.0):
                break
    except KeyboardInterrupt:
        pass
    finally:
        srv.LIFECYCLE.shutdown_event.set()
        srv.HUB.stop_all()
        for s in servers:
            try:
                s.shutdown()
                s.server_close()
            except Exception:
                pass
        # Clean up runtime.json only if it belongs to this PID
        try:
            if os.path.isfile(runtime_file):
                with open(runtime_file, "r", encoding="utf-8") as f:
                    info = json.load(f)
                if info.get("pid") == os.getpid():
                    os.remove(runtime_file)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if getattr(sys, "frozen", False):
            show_error_dialog(f"アプリの起動に失敗しました。\n\n詳細: {exc}")
        raise
