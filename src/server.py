#!/usr/bin/env python3
"""
MultiStream Viewer - Local Server (Official APIs Only)
Python 3 local relay with optional gRPC streaming.
- ZERO HTML scraping, ZERO unofficial endpoints (official APIs and official embeds only)
- Local URL parsing only (YouTube video URLs & Twitch channel URLs/names)
- Twitch live chat: Official OAuth Device Code Flow (Public Client) + Authenticated TLS IRC (chat:read)
- YouTube live chat: Official YouTube Data API v3 (BYOK: videos.list + liveChat/messages)
- Local credentials encrypted with Windows DPAPI (CryptProtectData)
- Localhost Host/Origin hardening, exclusive Windows port binding, & clean lifecycle auto-shutdown
"""

import base64
import datetime
import email.utils
import errno
import gzip
import hashlib
import http.client
import http.server
import json
import mimetypes
import os
import queue
import re
import select
import socket
import ssl
import struct
import sys
import tempfile
import threading
from zoneinfo import ZoneInfo
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

APP_ID = "MultiStreamViewer"
APP_VERSION = "1.0.1"

HOST_V4 = "127.0.0.1"
HOST_V6 = "::1"

TWITCH_DEFAULT_CLIENT_ID = "8blyasod2r8tsfbw8j35n4eh00jdk8"
TWITCH_OAUTH_DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TWITCH_OAUTH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_OAUTH_REVOKE_URL = "https://id.twitch.tv/oauth2/revoke"
TWITCH_HELIX_BASE = "https://api.twitch.tv/helix"
TWITCH_HELIX_USERS_URL = f"{TWITCH_HELIX_BASE}/users"
TWITCH_IRC_HOST = "irc.chat.twitch.tv"
TWITCH_IRC_PORT = 6697

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
YOUTUBE_GRPC_TARGET = "dns:///youtube.googleapis.com:443"

ALLOWED_EXTERNAL_HOSTS = frozenset({
    "console.cloud.google.com",
    "policies.google.com",
    "www.twitch.tv",
    "twitch.tv",
    "id.twitch.tv",
    "www.youtube.com",
    "youtube.com",
    "youtu.be",
    "m.youtube.com",
})


def validate_external_url(raw_url: str) -> str:
    """Strictly allow only https:// URLs on approved official domains (prevents arbitrary command/file open)."""
    url = str(raw_url or "").strip()
    if not url or len(url) > 2048 or any(ch in url for ch in ("\r", "\n", "\x00", " ", "\t")):
        raise ValueError("無効な URL です")
    parsed = urllib.parse.urlparse(url)
    if (parsed.scheme or "").lower() != "https":
        raise ValueError("https:// の外部リンクのみ開けます")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("無効な URL 形式です")
    if parsed.port is not None and parsed.port != 443:
        raise ValueError("許可されていないポートです")
    host = (parsed.hostname or "").lower()
    if host == "github.com":
        if not (parsed.path or "").lower().startswith("/suger0124/multistream-viewer"):
            raise ValueError("許可されていない GitHub パスです")
        return url
    if host not in ALLOWED_EXTERNAL_HOSTS:
        raise ValueError(f"許可されていないドメインです: {host}")
    return url


def open_external_url_in_default_browser(raw_url: str) -> str:
    """Open an allowlisted https:// URL in the OS default browser (outside isolated Chrome profile)."""
    clean_url = validate_external_url(raw_url)
    if sys.platform == "win32" and hasattr(os, "startfile"):
        os.startfile(clean_url)
    else:
        import webbrowser
        webbrowser.open(clean_url, new=2)
    return clean_url

# Explicit MIME types so broken Windows Registry overrides (e.g. .js -> text/plain)
# never break script/style execution under X-Content-Type-Options: nosniff.
STATIC_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

YT_SUPERCHAT_COLORS = {
    1: "#1565c0",
    2: "#00b8d4",
    3: "#00bfa5",
    4: "#ffb300",
    5: "#e65100",
    6: "#c2185b",
    7: "#d00000",
}


def get_resource_dir() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(here).lower() == "src":
        return os.path.dirname(here)
    return here


PUBLIC_DIR = os.path.join(get_resource_dir(), "public")


# ---------------------------------------------------------------------------
# Windows DPAPI encryption helpers (encrypts API keys & OAuth tokens per user)
# ---------------------------------------------------------------------------

def _dpapi_protect(plain_text: str) -> str:
    if not plain_text:
        return ""
    if sys.platform != "win32":
        raise CredentialError("Windows DPAPI で暗号化できません。保存を中止しました。")
    try:
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = plain_text.encode("utf-8")
        in_buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), in_buf)
        out_blob = DATA_BLOB()

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        crypt32.CryptProtectData.argtypes = [
            ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB),
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]

        CRYPTPROTECT_UI_FORBIDDEN = 0x01
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob), "MultiStreamViewer", None, None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob),
        )
        if not ok:
            raise OSError("CryptProtectData failed")
        try:
            enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
        return "dpapi:" + base64.b64encode(enc).decode("ascii")
    except Exception as exc:
        raise CredentialError("Windows DPAPI で暗号化できません。保存を中止しました。") from exc


def _dpapi_unprotect(stored: str) -> str:
    if not stored:
        return ""
    if stored.startswith("plain:"):
        try:
            return base64.b64decode(stored[6:], validate=True).decode("utf-8")
        except Exception:
            return ""
    if stored.startswith("dpapi:") and sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class DATA_BLOB(ctypes.Structure):
                _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

            enc = base64.b64decode(stored[6:])
            in_buf = ctypes.create_string_buffer(enc, len(enc))
            in_blob = DATA_BLOB(len(enc), in_buf)
            out_blob = DATA_BLOB()

            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
            crypt32.CryptUnprotectData.argtypes = [
                ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(DATA_BLOB),
                ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB),
            ]
            crypt32.CryptUnprotectData.restype = wintypes.BOOL
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]

            CRYPTPROTECT_UI_FORBIDDEN = 0x01
            ok = crypt32.CryptUnprotectData(
                ctypes.byref(in_blob), None, None, None, None,
                CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob),
            )
            if not ok:
                return ""
            try:
                raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            finally:
                kernel32.LocalFree(out_blob.pbData)
            return raw.decode("utf-8", errors="replace")
        except Exception:
            return ""
    return ""


def _mask_secret(val: str) -> str:
    if not val:
        return ""
    if len(val) <= 8:
        return "*" * len(val)
    return f"{val[:4]}...{val[-4:]}"


PACIFIC = ZoneInfo("America/Los_Angeles")


def _today_key() -> str:
    return datetime.datetime.now(PACIFIC).date().isoformat()


def _atomic_json(path: str, payload: dict):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder, delete=False)
    try:
        with tmp:
            json.dump(payload, tmp, ensure_ascii=False, indent=2)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        try:
            os.unlink(tmp.name)
        except FileNotFoundError:
            pass


class CredentialError(RuntimeError):
    pass


def _normalize_yt_poll_sec(val) -> int:
    if isinstance(val, str) and val.strip().lower() in ("stream", "realtime", "grpc"):
        return 0
    try:
        v = int(val)
    except Exception:
        return 0
    if v <= 7:
        return 0
    if v >= 13:
        return 15
    return 10


class CredentialStore:
    """Stores BYOK YouTube API key & Twitch OAuth Device Code tokens encrypted locally."""

    SECRETS = ("youtube_api_key", "twitch_access_token", "twitch_refresh_token")

    def __init__(self, data_dir: str):
        self.lock = threading.Lock()
        self.file_path = os.path.join(data_dir, "credentials.json")
        self.usage_path = os.path.join(data_dir, "youtube-usage.json")
        self.state = {
            "youtube_api_key": "", "youtube_poll_min_sec": 0,
            "twitch_client_id": TWITCH_DEFAULT_CLIENT_ID,
            "twitch_access_token": "", "twitch_refresh_token": "",
            "twitch_expires_at": 0.0, "twitch_user_login": "", "twitch_display_name": "",
        }
        self.read_error = False
        self.unreadable = {}
        self.pending = False
        self.refresh_retry_at = 0.0
        self.usage = {}
        self._load()

    def _load(self):
        try:
            with open(self.file_path, encoding="utf-8") as f:
                raw = json.load(f)
            loaded = dict(self.state)
            for name in self.SECRETS:
                stored = raw.get(name + "_enc", "")
                loaded[name] = _dpapi_unprotect(stored)
                if stored and not loaded[name]:
                    self.unreadable[name] = stored
            loaded["youtube_poll_min_sec"] = _normalize_yt_poll_sec(raw.get("youtube_poll_min_sec", 0))
            loaded["twitch_expires_at"] = float(raw.get("twitch_expires_at") or 0)
            for name in ("twitch_user_login", "twitch_display_name", "twitch_client_id"):
                loaded[name] = str(raw.get(name) or loaded[name]).strip()
            self.state = loaded
            # Migrate v1.0.0 only if every stored secret can be read.
            self.pending = not self.unreadable and any(
                str(raw.get(k + "_enc", "")).startswith("plain:") for k in self.SECRETS
            )
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            self.read_error = True
        self.retry_pending()
        try:
            with open(self.usage_path, encoding="utf-8") as f:
                usage = json.load(f)
            if usage.get("day") == _today_key():
                self.usage = {"day": usage["day"], "units": max(0, int(usage["units"])),
                              "search": max(0, int(usage["search"]))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def _commit_locked(self, updated):
        if self.read_error:
            raise CredentialError("認証情報を読み込めないため、元のファイルを保護しています。保存先と Windows ユーザーを確認してください。")
        payload = dict(updated)
        for name in self.SECRETS:
            value = payload.pop(name)
            if name in self.unreadable:
                if value or not str(self.unreadable[name]).startswith("dpapi:"):
                    raise CredentialError("復号できない認証情報があるため、上書きを中止しました。")
                payload[name + "_enc"] = self.unreadable[name]
            else:
                payload[name + "_enc"] = _dpapi_protect(value)
        try:
            _atomic_json(self.file_path, payload)
        except OSError as exc:
            raise CredentialError("認証情報を保存できません。空き容量と書き込み権限を確認してください。") from exc
        self.state = updated
        self.pending = False

    def retry_pending(self):
        with self.lock:
            if self.pending and not self.read_error:
                try:
                    self._commit_locked(self.state)
                except CredentialError:
                    pass

    def _reset_day_locked(self):
        today = _today_key()
        if self.usage.get("day") != today:
            self.usage = {"day": today, "units": 0, "search": 0}

    def get_usage(self) -> dict:
        with self.lock:
            self._reset_day_locked()
            return dict(self.usage)

    def get_public_status(self) -> dict:
        with self.lock:
            self._reset_day_locked()
            warning = ""
            if self.read_error or self.unreadable:
                warning = "保存済みの認証情報を一部または全部読み込めません。上書きを防止しています。保存先と Windows ユーザーを確認してください。"
            elif self.pending:
                warning = "認証情報の暗号化保存を再試行中です。終了前に保存先の空き容量と権限を確認してください。"
            if self.refresh_retry_at:
                warning += " Twitch の認証を更新できませんでした。連携情報は保持しています。再試行しても利用できない場合は再ログインしてください。"
            yt_key = self.state["youtube_api_key"]
            tw_tok = self.state["twitch_access_token"]
            return {
                "youtubeConfigured": bool(yt_key),
                "youtubeKeyMasked": _mask_secret(yt_key),
                "youtubePollMinSec": self.state["youtube_poll_min_sec"],
                "usage": dict(self.usage),
                "credentialWarning": warning,
                "twitchClientId": self.state["twitch_client_id"],
                "twitchLoggedIn": bool(tw_tok and self.state["twitch_user_login"]),
                "twitchUserLogin": self.state["twitch_user_login"],
                "twitchDisplayName": self.state["twitch_display_name"] or self.state["twitch_user_login"],
            }

    def set_youtube_config(self, api_key: str | None, poll_min_sec: int | None):
        with self.lock:
            updated = dict(self.state)
            if api_key is not None:
                if "youtube_api_key" in self.unreadable:
                    raise CredentialError("保存済みのキーを復号できないため、変更を中止しました。")
                updated["youtube_api_key"] = api_key.strip()
            if poll_min_sec is not None:
                updated["youtube_poll_min_sec"] = _normalize_yt_poll_sec(poll_min_sec)
            if updated == self.state and not self.read_error and not self.pending:
                return False
            self._commit_locked(updated)
            return True

    def get_youtube_config(self) -> tuple[str, int]:
        with self.lock:
            return self.state["youtube_api_key"], self.state["youtube_poll_min_sec"]

    def add_youtube_quota(self, units: int, *, searches: int = 0):
        with self.lock:
            self._reset_day_locked()
            self.usage["units"] += units
            self.usage["search"] += searches
            try:
                _atomic_json(self.usage_path, self.usage)
            except OSError:
                pass  # An estimate must never interrupt playback or change credentials.

    def set_twitch_tokens(self, client_id, access_token, refresh_token, expires_in,
                          user_login, display_name, *, replacing=None):
        with self.lock:
            if any(k.startswith("twitch_") for k in self.unreadable):
                raise CredentialError("保存済みの Twitch 認証情報を復号できないため、変更を中止しました。")
            if replacing is not None and self.state["twitch_access_token"] != replacing:
                return False  # Logout or account change while a refresh was in flight.
            updated = dict(self.state, twitch_client_id=client_id.strip(),
                           twitch_access_token=access_token.strip(),
                           twitch_refresh_token=refresh_token.strip(),
                           twitch_expires_at=time.time() + max(60.0, float(expires_in or 3600)),
                           twitch_user_login=user_login.strip().lower(),
                           twitch_display_name=display_name.strip())
            try:
                self._commit_locked(updated)
            except CredentialError:
                if replacing is None:
                    raise
                # A rotated refresh token may already have invalidated the previous one.
                self.state = updated
                self.pending = True
            self.refresh_retry_at = 0.0
            return True

    def get_twitch_auth(self) -> dict:
        with self.lock:
            return {
                "client_id": self.state["twitch_client_id"],
                "access_token": self.state["twitch_access_token"],
                "refresh_token": self.state["twitch_refresh_token"],
                "refresh_retry_at": self.refresh_retry_at,
                "expires_at": self.state["twitch_expires_at"],
                "user_login": self.state["twitch_user_login"],
                "display_name": self.state["twitch_display_name"],
            }

    def clear_twitch_tokens(self):
        with self.lock:
            if any(k.startswith("twitch_") for k in self.unreadable):
                raise CredentialError("保存済みの Twitch 認証情報を復号できないため、変更を中止しました。")
            old = self.state
            self._commit_locked(dict(old, twitch_access_token="", twitch_refresh_token="",
                                     twitch_expires_at=0.0, twitch_user_login="", twitch_display_name=""))
            self.refresh_retry_at = 0.0
            return old["twitch_client_id"], old["twitch_access_token"]


CREDS: CredentialStore


def set_data_dir(data_dir: str):
    global CREDS
    CREDS = CredentialStore(data_dir)


# ---------------------------------------------------------------------------
# Official HTTP API helpers (Twitch OAuth / Helix & YouTube Data API v3)
# ---------------------------------------------------------------------------

def _parse_http_date_header(date_header: str | None) -> float | None:
    if not date_header:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(date_header)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _parse_iso_timestamp(iso_str: str | None) -> float | None:
    s = (iso_str or "").strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(.*)$", s)
        if m:
            base, frac, tz = m.group(1), m.group(2), m.group(3)
            if frac:
                frac = (frac + "000000")[:6]
                s = f"{base}.{frac}{tz}"
            else:
                s = f"{base}{tz}"
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def compute_youtube_batch_delays(
    messages: list[dict],
    wait_ms: int,
    prev_server_ts: float | None,
    curr_server_ts: float,
    elapsed_sec: float,
) -> list[int]:
    """Preserve real publishedAt cadence with a gentle front-loading curve.

    - Uses each message's real publishedAt relative position u in [0, 1], keeping bursts
      and quiet gaps intact rather than spacing blindly by array index.
    - Applies a gentle curve f(u) = 0.60 * u + 0.40 * (u ** 1.7) (slope 0.60 -> 1.28,
      ~2.1x density ratio) so ~50% of comments appear within the first ~3.0s and ~74%
      within ~5.0s on 10s polls without an abrupt surge at poll boundaries.
    - Caps max spread at ~7.2s for 10s polls (~16.0s for 20s polls) so the last comment
      stays visible across screen (~6s scroll) past the next poll arrival.
    - Short bursts (pub_span_ms <= max_spread_ms) keep their own short span without
      artificial stretching.
    """
    count = len(messages)
    if count == 0:
        return []
    if count == 1:
        return [0]

    max_spread_ms = min(
        float(wait_ms) * 0.80,
        max(float(wait_ms) * 0.65, float(wait_ms) - 2800.0),
    )
    max_spread_ms = max(1200.0, max_spread_ms)
    max_delay = int(round(max_spread_ms))

    def _gentle_curve(u: float) -> float:
        u = max(0.0, min(1.0, u))
        return 0.60 * u + 0.40 * (u ** 1.7)

    pub_list = [m.get("_pub_ts") for m in messages]
    valid_pubs = [t for t in pub_list if isinstance(t, (int, float))]

    delays: list[int] = []
    if len(valid_pubs) >= 2:
        min_pub = min(valid_pubs)
        max_pub = max(valid_pubs)
        pub_span_ms = max(0.0, (max_pub - min_pub) * 1000.0)

        if pub_span_ms < 50.0:
            # All messages share essentially the same timestamp: gentle ripple without stretching
            step = min(140.0, max_spread_ms / max(count, 1))
            delays = [min(max_delay, int(round(i * step))) for i in range(count)]
        else:
            effective_span = min(pub_span_ms, max_spread_ms)
            denom = max(count - 1, 1)
            for idx, pub_ts in enumerate(pub_list):
                if isinstance(pub_ts, (int, float)):
                    u = max(0.0, min(1.0, ((pub_ts - min_pub) * 1000.0) / pub_span_ms))
                else:
                    u = idx / denom
                d = int(round(_gentle_curve(u) * effective_span))
                delays.append(max(0, min(max_delay, d)))
    else:
        effective_span = min(max_spread_ms, (count - 1) * 500.0)
        denom = max(count - 1, 1)
        delays = [
            max(0, min(max_delay, int(round(_gentle_curve(i / denom) * effective_span))))
            for i in range(count)
        ]

    # Keep monotonic order with subtle 35ms micro-stagger only for identical timestamps
    prev_d = -1
    for i in range(count):
        if i == 0:
            delays[i] = 0
        elif delays[i] <= prev_d:
            delays[i] = min(max_delay, prev_d + 35)
        prev_d = delays[i]
    return delays


def compute_youtube_stream_chunk_delays(messages: list[dict]) -> list[int]:
    """Low-latency micro-pacing for messages arriving together in one live gRPC frame."""
    count = len(messages)
    if count == 0:
        return []
    if count == 1:
        return [0]

    max_spread_ms = 1500.0
    max_delay = int(max_spread_ms)
    pub_list = [m.get("_pub_ts") for m in messages]
    valid_pubs = [t for t in pub_list if isinstance(t, (int, float))]

    delays: list[int] = []
    if len(valid_pubs) >= 2:
        min_pub = min(valid_pubs)
        max_pub = max(valid_pubs)
        span_ms = max(0.0, (max_pub - min_pub) * 1000.0)
        if span_ms < 50.0:
            step = min(90.0, max_spread_ms / max(count, 1))
            delays = [min(max_delay, int(round(i * step))) for i in range(count)]
        else:
            scale = 1.0 if span_ms <= max_spread_ms else (max_spread_ms / span_ms)
            denom = max(count - 1, 1)
            for idx, pub_ts in enumerate(pub_list):
                if isinstance(pub_ts, (int, float)):
                    d = int(round(max(0.0, (pub_ts - min_pub) * 1000.0) * scale))
                else:
                    d = int(round((idx / denom) * min(span_ms, max_spread_ms)))
                delays.append(max(0, min(max_delay, d)))
    else:
        step = min(120.0, max_spread_ms / max(count, 1))
        delays = [min(max_delay, int(round(i * step))) for i in range(count)]

    prev_d = -1
    for i in range(count):
        if i == 0:
            delays[i] = 0
        elif delays[i] <= prev_d:
            delays[i] = min(max_delay, prev_d + 35)
        prev_d = delays[i]
    return delays


class _YouTubeGrpcManager:
    """Lazy-loaded shared HTTP/2 gRPC channel for YouTube liveChatMessages.streamList."""

    def __init__(self):
        self.lock = threading.Lock()
        self._loaded = False
        self._available = False
        self._grpc = None
        self._pb2 = None
        self._pb2_grpc = None
        self._channel = None
        self._stub = None

    def _ensure_loaded_locked(self) -> bool:
        if self._loaded:
            return self._available
        self._loaded = True
        try:
            import grpc  # type: ignore
            import stream_list_pb2  # type: ignore
            import stream_list_pb2_grpc  # type: ignore
            self._grpc = grpc
            self._pb2 = stream_list_pb2
            self._pb2_grpc = stream_list_pb2_grpc
            self._available = True
        except Exception:
            self._available = False
        return self._available

    def get_client(self):
        """Return (grpc_mod, pb2_mod, stub) or None if gRPC is unavailable."""
        with self.lock:
            if not self._ensure_loaded_locked():
                return None
            if self._channel is None:
                creds = self._grpc.ssl_channel_credentials()
                opts = [
                    ("grpc.keepalive_time_ms", 30_000),
                    ("grpc.keepalive_timeout_ms", 10_000),
                    ("grpc.keepalive_permit_without_calls", 0),
                    ("grpc.http2.max_pings_without_data", 0),
                ]
                self._channel = self._grpc.secure_channel(YOUTUBE_GRPC_TARGET, creds, options=opts)
                self._stub = self._pb2_grpc.V3DataLiveChatMessageServiceStub(self._channel)
            return self._grpc, self._pb2, self._stub

    def close(self):
        with self.lock:
            ch = self._channel
            self._channel = None
            self._stub = None
        if ch is not None:
            try:
                ch.close()
            except Exception:
                pass


YT_GRPC = _YouTubeGrpcManager()


def _http_request_json_with_date(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    form_data: dict | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict, float | None]:
    hdrs = {"Accept": "application/json", "Accept-Encoding": "gzip"}
    if headers:
        hdrs.update(headers)
    data = None
    if form_data is not None:
        data = urllib.parse.urlencode(form_data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            srv_ts = _parse_http_date_header(resp.headers.get("Date"))
            raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            body = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
            return resp.status, body, srv_ts
    except urllib.error.HTTPError as e:
        srv_ts = _parse_http_date_header(e.headers.get("Date") if e.headers else None)
        raw = e.read()
        if e.headers and e.headers.get("Content-Encoding") == "gzip":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
        try:
            body = json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
        except Exception:
            body = {"message": raw.decode("utf-8", errors="replace")[:300]}
        return e.code, body, srv_ts


def _http_request_json(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    form_data: dict | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict]:
    status, body, _ = _http_request_json_with_date(
        url, method=method, headers=headers, form_data=form_data, timeout=timeout
    )
    return status, body


def twitch_fetch_me(client_id: str, access_token: str) -> tuple[str, str]:
    """Fetch authenticated Twitch user's login & display_name via official Helix GET /users."""
    status, data = _http_request_json(
        TWITCH_HELIX_USERS_URL,
        headers={
            "Client-Id": client_id,
            "Authorization": f"Bearer {access_token}",
        },
        timeout=8.0,
    )
    if status != 200:
        msg = data.get("message") or f"HTTP {status}"
        raise RuntimeError(f"Twitch ユーザー情報取得失敗: {msg}")
    users = data.get("data") or []
    if not users:
        raise RuntimeError("Twitch ユーザー情報を取得できませんでした")
    u = users[0]
    return str(u.get("login") or "").lower(), str(u.get("display_name") or u.get("login") or "")


_TWITCH_REFRESH_LOCK = threading.Lock()


def twitch_refresh_token_if_needed(force: bool = False, rejected_token: str = "") -> tuple[str, str]:
    # Only one consumer may exchange the current refresh token at a time.
    with _TWITCH_REFRESH_LOCK:
        auth = CREDS.get_twitch_auth()
        token, login = auth["access_token"], auth["user_login"]
        if not token or not login:
            return "", ""
        if rejected_token and rejected_token != token:
            return login, token
        if not force and time.time() < auth["expires_at"] - 120:
            return login, token

        if time.monotonic() < auth["refresh_retry_at"]:
            return ("", "") if force else (login, token)
        if auth["refresh_token"]:
            try:
                status, data = _http_request_json(
                    TWITCH_OAUTH_TOKEN_URL, method="POST", timeout=10.0,
                    form_data={"client_id": auth["client_id"], "grant_type": "refresh_token",
                               "refresh_token": auth["refresh_token"]},
                )
            except (OSError, ValueError, http.client.HTTPException):
                status, data = 0, {}
            if status == 200 and data.get("access_token"):
                new_token = data["access_token"]
                if CREDS.set_twitch_tokens(
                    auth["client_id"], new_token, data.get("refresh_token") or auth["refresh_token"],
                    data.get("expires_in") or 14400, login, auth["display_name"], replacing=token,
                ):
                    return login, new_token
                return "", ""
        # Never delete stored tokens on an API/transport error.
        with CREDS.lock:
            if CREDS.state["twitch_access_token"] != token:
                return "", ""
            CREDS.refresh_retry_at = time.monotonic() + 30
        return ("", "") if force else (login, token)


def twitch_revoke_current_token() -> bool:
    client_id, token = CREDS.clear_twitch_tokens()
    twitch_clear_helix_cache()
    if not token:
        return True
    try:
        status, _ = _http_request_json(
            TWITCH_OAUTH_REVOKE_URL, method="POST", timeout=6.0,
            form_data={"client_id": client_id, "token": token},
        )
        return status == 200
    except Exception:
        return False


class TwitchDeviceAuthManager:
    """Manages Twitch OAuth Device Code Flow (Public Client, no Client Secret needed)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {
            "status": "idle",  # idle | pending | authorized | error
            "userCode": "",
            "verificationUri": "",
            "expiresAt": 0.0,
            "error": "",
        }
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    def get_state(self) -> dict:
        with self.lock:
            st = dict(self.state)
            if st["status"] == "pending" and time.time() > st["expiresAt"]:
                st["status"] = "error"
                st["error"] = "認証コードの有効期限が切れました。もう一度お試しください。"
            return st

    def start(self, client_id: str) -> dict:
        cid = client_id.strip()
        if not cid or not re.match(r"^[a-zA-Z0-9]{15,64}$", cid):
            raise ValueError("有効な Twitch Client-ID を入力してください")

        with self.lock:
            self._cancel.set()
            cancel_ev = threading.Event()
            self._cancel = cancel_ev
        status, data = _http_request_json(
            TWITCH_OAUTH_DEVICE_URL,
            method="POST",
            form_data={"client_id": cid, "scopes": "chat:read"},
            timeout=10.0,
        )
        if status != 200 or not data.get("device_code"):
            msg = data.get("message") or f"HTTP {status}"
            raise RuntimeError(f"Twitch 認証開始に失敗しました: {msg}")

        device_code = str(data["device_code"])
        user_code = str(data.get("user_code") or "")
        verification_uri = str(data.get("verification_uri") or "https://www.twitch.tv/activate")
        interval = max(5, int(data.get("interval") or 5))
        expires_in = max(60, int(data.get("expires_in") or 1800))
        expires_at = time.time() + expires_in

        with self.lock:
            if cancel_ev.is_set():
                return dict(self.state)
            self.state = {
                "status": "pending",
                "userCode": user_code,
                "verificationUri": verification_uri,
                "expiresAt": expires_at,
                "error": "",
            }

        def _poll():
            while not cancel_ev.is_set() and not LIFECYCLE.shutdown_event.is_set():
                if time.time() >= expires_at:
                    with self.lock:
                        if cancel_ev.is_set():
                            return
                        self.state["status"] = "error"
                        self.state["error"] = "認証コードの有効期限が切れました"
                    return
                if cancel_ev.wait(interval):
                    return
                try:
                    code, resp = _http_request_json(
                        TWITCH_OAUTH_TOKEN_URL,
                        method="POST",
                        form_data={
                            "client_id": cid,
                            "device_code": device_code,
                            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                        },
                        timeout=10.0,
                    )
                    if code == 200 and resp.get("access_token"):
                        acc = str(resp["access_token"])
                        ref = str(resp.get("refresh_token") or "")
                        exp = float(resp.get("expires_in") or 14400)
                        login, display = twitch_fetch_me(cid, acc)
                        with self.lock:
                            if cancel_ev.is_set():
                                return
                            CREDS.set_twitch_tokens(cid, acc, ref, exp, login, display)
                            twitch_clear_helix_cache()
                            self.state["status"] = "authorized"
                            self.state["error"] = ""
                        HUB.restart_platform("twitch")
                        return
                    err_msg = str(resp.get("message") or "").lower()
                    if "authorization_pending" in err_msg:
                        continue
                    if "slow_down" in err_msg:
                        cancel_ev.wait(3)
                        continue
                    with self.lock:
                        if cancel_ev.is_set():
                            return
                        self.state["status"] = "error"
                        self.state["error"] = resp.get("message") or f"認証エラー (HTTP {code})"
                    return
                except Exception as e:
                    with self.lock:
                        if cancel_ev.is_set():
                            return
                        self.state["status"] = "error"
                        self.state["error"] = str(e) if isinstance(e, CredentialError) else "Twitch 認証中に通信エラーが発生しました"
                    return

        t = threading.Thread(target=_poll, name="twitch-device-auth", daemon=True)
        self._thread = t
        t.start()
        return self.get_state()

    def cancel(self):
        with self.lock:
            self._cancel.set()
            self.state["status"] = "idle"
            self.state["error"] = ""


TWITCH_AUTH_FLOW = TwitchDeviceAuthManager()


# ---------------------------------------------------------------------------
# Official Twitch Helix API helpers (Live list, Search, Viewer counts)
# Uses the user's official OAuth User Access Token (zero scraping / zero GQL).
# ---------------------------------------------------------------------------

class TwitchAuthRequiredError(RuntimeError):
    pass


_TWITCH_HELIX_CACHE: dict[str, tuple[float, object]] = {}
_TWITCH_HELIX_CACHE_LOCK = threading.Lock()


def twitch_clear_helix_cache():
    with _TWITCH_HELIX_CACHE_LOCK:
        _TWITCH_HELIX_CACHE.clear()


def _twitch_cache_get(key: str, ttl: float):
    now = time.time()
    with _TWITCH_HELIX_CACHE_LOCK:
        hit = _TWITCH_HELIX_CACHE.get(key)
        if hit and (now - hit[0]) < ttl:
            return hit[1]
    return None


def _twitch_cache_set(key: str, value):
    now = time.time()
    with _TWITCH_HELIX_CACHE_LOCK:
        if len(_TWITCH_HELIX_CACHE) > 160:
            oldest = sorted(_TWITCH_HELIX_CACHE.items(), key=lambda kv: kv[1][0])[:50]
            for k, _ in oldest:
                _TWITCH_HELIX_CACHE.pop(k, None)
        _TWITCH_HELIX_CACHE[key] = (now, value)


def _twitch_helix_get(endpoint: str, params: list[tuple[str, str]] | None = None, timeout: float = 8.0) -> dict:
    """Call official Twitch Helix GET endpoint with authenticated user token."""
    auth = CREDS.get_twitch_auth()
    client_id = auth["client_id"]
    _, access_token = twitch_refresh_token_if_needed(force=False)
    if not client_id or not access_token:
        raise TwitchAuthRequiredError("Twitch にログインすると検索・ライブ一覧・同接取得が利用できます")

    qs = urllib.parse.urlencode(params or [])
    url = f"{TWITCH_HELIX_BASE}/{endpoint.lstrip('/')}" + (f"?{qs}" if qs else "")

    for attempt in range(2):
        status, data = _http_request_json(
            url,
            headers={
                "Client-Id": client_id,
                "Authorization": f"Bearer {access_token}",
            },
            timeout=timeout,
        )
        if status == 200:
            return data
        if status == 401 and attempt == 0:
            _, new_tok = twitch_refresh_token_if_needed(force=True, rejected_token=access_token)
            if not new_tok:
                raise TwitchAuthRequiredError("Twitch の再ログインが必要です")
            access_token = new_tok
            continue
        if status == 401:
            raise TwitchAuthRequiredError("Twitch の再ログインが必要です")
        if status == 429:
            raise RuntimeError("Twitch API のレート制限に達しました。少し待ってから再試行してください")
        msg = data.get("message") or f"HTTP {status}"
        raise RuntimeError(f"Twitch API エラー: {msg}")
    raise RuntimeError("Twitch API リクエストに失敗しました")


def _format_twitch_helix_stream(item: dict) -> dict:
    login = str(item.get("user_login") or "").strip().lower()
    display = str(item.get("user_name") or login).strip()
    thumb = str(item.get("thumbnail_url") or "").replace("{width}", "320").replace("{height}", "180")
    return {
        "platform": "twitch",
        "target": login,
        "channel": login,
        "login": login,
        "displayName": display,
        "title": str(item.get("title") or display),
        "author": display,
        "gameName": str(item.get("game_name") or ""),
        "viewerCount": int(item.get("viewer_count") or 0),
        "isLive": True,
        "thumbnail": thumb,
        "startedAt": str(item.get("started_at") or ""),
        "language": str(item.get("language") or ""),
        "playableInEmbed": True,
        "url": f"https://www.twitch.tv/{login}",
    }


def twitch_helix_get_live_streams(language: str = "ja", limit: int = 30, force: bool = False) -> list[dict]:
    """Fetch top live Twitch streams sorted by viewer_count descending via GET /helix/streams."""
    lang = "ja" if str(language or "").lower() == "ja" else ""
    lim = max(1, min(int(limit or 30), 50))
    cache_key = f"live:{lang}:{lim}"
    if not force:
        cached = _twitch_cache_get(cache_key, 25.0)
        if cached is not None:
            return list(cached)

    params: list[tuple[str, str]] = [("first", str(lim))]
    if lang:
        params.append(("language", lang))
    data = _twitch_helix_get("streams", params)
    streams = [
        _format_twitch_helix_stream(it)
        for it in (data.get("data") or [])
        if str(it.get("user_login") or "").strip()
    ]
    _twitch_cache_set(cache_key, streams)
    return list(streams)


def twitch_helix_get_streams_by_logins(logins: list[str], force: bool = False) -> dict[str, dict]:
    """Batch-fetch live status & viewer_count for up to 200 Twitch channel logins."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in logins:
        ch = re.sub(r"[^a-z0-9_]", "", str(raw or "").strip().lower())
        if len(ch) >= 2 and ch not in seen:
            seen.add(ch)
            cleaned.append(ch)
            if len(cleaned) >= 200:
                break
    if not cleaned:
        return {}

    cache_key = "status:" + ",".join(sorted(cleaned))
    if not force:
        cached = _twitch_cache_get(cache_key, 25.0)
        if cached is not None:
            return dict(cached)

    result: dict[str, dict] = {}
    for i in range(0, len(cleaned), 100):
        chunk = cleaned[i:i + 100]
        params = [("user_login", ch) for ch in chunk]
        data = _twitch_helix_get("streams", params)
        for it in (data.get("data") or []):
            fmt = _format_twitch_helix_stream(it)
            if fmt["login"]:
                result[fmt["login"]] = fmt

    _twitch_cache_set(cache_key, result)
    return dict(result)


def twitch_helix_search(query: str, live_only: bool = True, language: str = "ja", force: bool = False) -> list[dict]:
    """Search Twitch channels & game categories via official Helix endpoints and attach viewer_count."""
    q = str(query or "").strip()
    if not q:
        return []
    lang = "ja" if str(language or "").lower() == "ja" else ""
    cache_key = f"search:{q.lower()}:{int(bool(live_only))}:{lang}"
    if not force:
        cached = _twitch_cache_get(cache_key, 20.0)
        if cached is not None:
            return list(cached)

    # 1. Search channels (streamer display names & logins)
    ch_params: list[tuple[str, str]] = [
        ("query", q),
        ("first", "25"),
        ("live_only", "true" if live_only else "false"),
    ]
    ch_data = _twitch_helix_get("search/channels", ch_params)
    ch_items = ch_data.get("data") or []

    streams_by_login: dict[str, dict] = {}
    channel_match_logins: set[str] = set()
    offline_items: list[dict] = []
    live_user_ids: list[str] = []

    for it in ch_items:
        login = str(it.get("broadcaster_login") or "").strip().lower()
        if not login:
            continue
        channel_match_logins.add(login)
        display = str(it.get("display_name") or login).strip()
        is_live = bool(it.get("is_live"))
        uid = str(it.get("id") or "").strip()
        if is_live and uid:
            live_user_ids.append(uid)
            # Provisional entry in case /streams lags by a few seconds
            streams_by_login[login] = {
                "platform": "twitch",
                "target": login,
                "channel": login,
                "login": login,
                "displayName": display,
                "title": str(it.get("title") or display),
                "author": display,
                "gameName": str(it.get("game_name") or ""),
                "viewerCount": 0,
                "isLive": True,
                "thumbnail": str(it.get("thumbnail_url") or ""),
                "startedAt": str(it.get("started_at") or ""),
                "language": str(it.get("broadcaster_language") or ""),
                "playableInEmbed": True,
                "url": f"https://www.twitch.tv/{login}",
            }
        elif not live_only:
            offline_items.append({
                "platform": "twitch",
                "target": login,
                "channel": login,
                "login": login,
                "displayName": display,
                "title": str(it.get("title") or ""),
                "author": display,
                "gameName": str(it.get("game_name") or ""),
                "viewerCount": 0,
                "isLive": False,
                "thumbnail": str(it.get("thumbnail_url") or ""),
                "startedAt": "",
                "language": str(it.get("broadcaster_language") or ""),
                "playableInEmbed": True,
                "url": f"https://www.twitch.tv/{login}",
            })

    # 2. Cross-reference live channel search hits with GET /helix/streams to attach exact viewer_count
    if live_user_ids:
        id_params = [("user_id", uid) for uid in list(dict.fromkeys(live_user_ids))[:100]]
        st_data = _twitch_helix_get("streams", id_params)
        for st in (st_data.get("data") or []):
            fmt = _format_twitch_helix_stream(st)
            if fmt["login"]:
                streams_by_login[fmt["login"]] = fmt

    # 3. Also search game/category matches (e.g. VALORANT, Apex, 雑談) so game queries return live streams
    q_low = q.lower()
    if len(q) >= 2:
        try:
            cat_data = _twitch_helix_get("search/categories", [("query", q), ("first", "3")])
            cats = cat_data.get("data") or []
            matched_cat = None
            for idx, c in enumerate(cats):
                cname = str(c.get("name") or "").lower()
                if q_low in cname or cname in q_low or (idx == 0 and len(streams_by_login) < 5):
                    matched_cat = c
                    break
            if matched_cat and matched_cat.get("id"):
                cat_id = str(matched_cat["id"])
                cat_params: list[tuple[str, str]] = [("game_id", cat_id), ("first", "25")]
                if lang:
                    cat_params.append(("language", lang))
                cat_streams_data = _twitch_helix_get("streams", cat_params)
                cat_streams = cat_streams_data.get("data") or []
                if lang and len(cat_streams) < 5:
                    fallback_data = _twitch_helix_get("streams", [("game_id", cat_id), ("first", "20")])
                    cat_streams = cat_streams + (fallback_data.get("data") or [])
                for st in cat_streams:
                    fmt = _format_twitch_helix_stream(st)
                    if fmt["login"] and fmt["login"] not in streams_by_login:
                        streams_by_login[fmt["login"]] = fmt
        except TwitchAuthRequiredError:
            raise
        except Exception:
            pass

    # 4. Sort: exact live channel hit -> partial live channel hit -> category live hits (all by viewers desc) -> offline
    def _live_sort_key(item: dict):
        lg = item["login"]
        dn = item["displayName"].lower()
        exact = 0 if (lg == q_low or dn == q_low) else 1
        name_hit = 0 if (lg in channel_match_logins and (q_low in lg or q_low in dn)) else 1
        return (exact, name_hit, -int(item.get("viewerCount") or 0), lg)

    live_results = sorted(streams_by_login.values(), key=_live_sort_key)

    if live_only:
        final = live_results[:35]
    else:
        seen_live = {x["login"] for x in live_results}
        off_filtered = [x for x in offline_items if x["login"] not in seen_live]
        off_filtered.sort(key=lambda x: (0 if (x["login"] == q_low or x["displayName"].lower() == q_low) else 1, x["login"]))
        final = (live_results + off_filtered)[:35]

    _twitch_cache_set(cache_key, final)
    return list(final)


# ---------------------------------------------------------------------------
# Official YouTube Data API v3 helpers (BYOK, zero scraping)
# ---------------------------------------------------------------------------

class YouTubeDailyLimit(RuntimeError):
    pass


def _check_daily_limit(data):
    errors = (data.get("error") or {}).get("errors") or []
    if any(item.get("reason") in ("quotaExceeded", "dailyLimitExceeded") for item in errors):
        raise YouTubeDailyLimit("YouTube API の日次上限に達しました")


class YouTubeAuthRequiredError(RuntimeError):
    pass


_YT_VIDEO_META_CACHE: dict[str, tuple[float, dict]] = {}
_YT_VIDEO_META_LOCK = threading.Lock()
_YT_SEARCH_CACHE: dict[str, tuple[float, list[dict]]] = {}
_YT_SEARCH_CACHE_LOCK = threading.Lock()


def yt_clear_search_cache():
    with _YT_SEARCH_CACHE_LOCK:
        _YT_SEARCH_CACHE.clear()
    with _YT_VIDEO_META_LOCK:
        _YT_VIDEO_META_CACHE.clear()


def _require_youtube_api_key() -> str:
    api_key, _ = CREDS.get_youtube_config()
    if not api_key:
        raise YouTubeAuthRequiredError("YouTube API キーを設定すると検索・チャンネルブックマークが利用できます")
    return api_key


def _yt_format_api_error(status: int, data: dict) -> str:
    err_info = data.get("error") or {}
    msg = str(err_info.get("message") or f"HTTP {status}")
    reasons = [str(e.get("reason") or "") for e in (err_info.get("errors") or [])]
    if "quotaExceeded" in reasons or (status == 403 and "quota" in msg.lower()):
        return "YouTube API の日次クォータ上限に達しました"
    if "keyInvalid" in reasons or (status == 400 and "api key" in msg.lower()):
        return "YouTube API キーが無効です（API連携を確認してください）"
    return f"YouTube API エラー: {msg}"


def _yt_pick_thumbnail(thumbs: dict | None) -> str:
    if not isinstance(thumbs, dict):
        return ""
    for k in ("medium", "high", "default", "standard"):
        entry = thumbs.get(k)
        if isinstance(entry, dict) and entry.get("url"):
            return str(entry["url"])
    return ""


def _yt_format_video_item(item: dict) -> dict:
    vid = str(item.get("id") or "").strip()
    sn = item.get("snippet") or {}
    st = item.get("status") or {}
    lsd = item.get("liveStreamingDetails") or {}
    actual_start = str(lsd.get("actualStartTime") or "")
    actual_end = str(lsd.get("actualEndTime") or "")
    lbc = str(sn.get("liveBroadcastContent") or "").lower()
    is_live = (lbc == "live") or (bool(actual_start) and not actual_end)
    raw_viewers = lsd.get("concurrentViewers")
    try:
        viewers = int(raw_viewers) if raw_viewers is not None else 0
    except (ValueError, TypeError):
        viewers = 0
    return {
        "platform": "youtube",
        "target": vid,
        "videoId": vid,
        "title": str(sn.get("title") or ""),
        "author": str(sn.get("channelTitle") or ""),
        "channelId": str(sn.get("channelId") or ""),
        "viewerCount": max(0, viewers),
        "isLive": is_live,
        "thumbnail": _yt_pick_thumbnail(sn.get("thumbnails")),
        "startedAt": actual_start,
        "playableInEmbed": st.get("embeddable", True) is not False,
        "activeLiveChatId": str(lsd.get("activeLiveChatId") or ""),
        "ended": bool(actual_end),
        "url": f"https://www.youtube.com/watch?v={vid}",
    }


def yt_api_get_videos_batch(video_ids: list[str], api_key: str) -> list[dict]:
    """Batch-fetch up to 50 YouTube videos via official videos.list (cost: 1 unit total)."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in video_ids:
        vid = str(raw or "").strip()
        if re.match(r"^[A-Za-z0-9_-]{11}$", vid) and vid not in seen:
            seen.add(vid)
            cleaned.append(vid)
            if len(cleaned) >= 50:
                break
    if not cleaned:
        return []

    qs = urllib.parse.urlencode({
        "part": "liveStreamingDetails,snippet,status",
        "id": ",".join(cleaned),
        "key": api_key,
    })
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/videos?{qs}", timeout=10.0)
    CREDS.add_youtube_quota(1)
    if status != 200:
        raise RuntimeError(_yt_format_api_error(status, data))

    now = time.time()
    by_id: dict[str, dict] = {}
    for item in (data.get("items") or []):
        fmt = _yt_format_video_item(item)
        if fmt["videoId"]:
            by_id[fmt["videoId"]] = fmt
            with _YT_VIDEO_META_LOCK:
                _YT_VIDEO_META_CACHE[fmt["videoId"]] = (now, {
                    "videoId": fmt["videoId"],
                    "title": fmt["title"],
                    "author": fmt["author"],
                    "channelId": fmt["channelId"],
                    "playableInEmbed": fmt["playableInEmbed"],
                    "activeLiveChatId": fmt["activeLiveChatId"],
                    "ended": fmt["ended"],
                })
    return [by_id[v] for v in cleaned if v in by_id]


def yt_api_search_live(query: str, max_results: int = 15, force: bool = False) -> list[dict]:
    """Search live YouTube streams via official search.list (1 search) + videos.list (1 unit)."""
    api_key = _require_youtube_api_key()
    q = str(query or "").strip()
    if not q:
        return []
    lim = max(1, min(int(max_results or 15), 25))
    cache_key = f"yt_search:{q.lower()}:{lim}"
    now = time.time()
    if not force:
        with _YT_SEARCH_CACHE_LOCK:
            hit = _YT_SEARCH_CACHE.get(cache_key)
            if hit and (now - hit[0]) < 60.0:
                return list(hit[1])

    qs = urllib.parse.urlencode({
        "part": "snippet",
        "type": "video",
        "eventType": "live",
        "q": q,
        "maxResults": str(lim),
        "key": api_key,
    })
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/search?{qs}", timeout=12.0)
    CREDS.add_youtube_quota(0, searches=1)
    if status != 200:
        try:
            _check_daily_limit(data)
        except YouTubeDailyLimit:
            raise RuntimeError("YouTube の本日の検索上限に達しました。動画 URL から追加できます。")
        raise RuntimeError(_yt_format_api_error(status, data))

    video_ids: list[str] = []
    for item in (data.get("items") or []):
        vid = str((item.get("id") or {}).get("videoId") or "").strip()
        if vid and vid not in video_ids:
            video_ids.append(vid)

    if not video_ids:
        with _YT_SEARCH_CACHE_LOCK:
            _YT_SEARCH_CACHE[cache_key] = (now, [])
        return []

    details = yt_api_get_videos_batch(video_ids, api_key)
    live_only = [d for d in details if d.get("isLive")]
    q_low = q.lower()

    def _sort_key(item: dict):
        author_l = str(item.get("author") or "").lower()
        title_l = str(item.get("title") or "").lower()
        exact = 0 if (author_l == q_low or q_low in author_l) else (1 if q_low in title_l else 2)
        return (exact, -int(item.get("viewerCount") or 0))

    live_only.sort(key=_sort_key)

    with _YT_SEARCH_CACHE_LOCK:
        if len(_YT_SEARCH_CACHE) > 80:
            oldest = sorted(_YT_SEARCH_CACHE.items(), key=lambda kv: kv[1][0])[:30]
            for k, _ in oldest:
                _YT_SEARCH_CACHE.pop(k, None)
        _YT_SEARCH_CACHE[cache_key] = (now, live_only)
    return list(live_only)


def _parse_youtube_channel_input(raw_input: str) -> tuple[str, str]:
    """Parse a YouTube channel URL, @handle, UC... channel ID, or video URL locally (zero scraping)."""
    s = str(raw_input or "").strip()
    if not s:
        raise ValueError("YouTube チャンネル URL または @ハンドル を入力してください")

    if re.match(r"^UC[A-Za-z0-9_-]{22}$", s):
        return "id", s

    if s.startswith("@") and not re.search(r"[\s/?#]", s):
        return "forHandle", urllib.parse.unquote(s)

    if re.match(r"^(www\.|m\.)?(youtube\.com|youtu\.be)/", s, re.IGNORECASE):
        s = "https://" + s

    parsed = urllib.parse.urlparse(s)
    host = (parsed.hostname or "").lower()
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        parts = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p]
        if host == "youtu.be" and parts and re.match(r"^[A-Za-z0-9_-]{11}$", parts[0]):
            return "videoId", parts[0]
        qs = urllib.parse.parse_qs(parsed.query)
        if "v" in qs and qs["v"] and re.match(r"^[A-Za-z0-9_-]{11}$", qs["v"][0]):
            return "videoId", qs["v"][0]
        if parts:
            p0 = parts[0]
            if p0.startswith("@"):
                return "forHandle", p0
            if p0.lower() == "channel" and len(parts) >= 2 and re.match(r"^UC[A-Za-z0-9_-]{22}$", parts[1]):
                return "id", parts[1]
            if p0.lower() == "user" and len(parts) >= 2:
                return "forUsername", parts[1]
            if p0.lower() == "c" and len(parts) >= 2:
                return "forHandle", "@" + parts[1].lstrip("@")
            if p0.lower() in ("live", "embed", "shorts") and len(parts) >= 2 and re.match(r"^[A-Za-z0-9_-]{11}$", parts[1]):
                return "videoId", parts[1]

    raise ValueError("YouTube チャンネル URL（youtube.com/@... / /channel/UC...）または @ハンドル を入力してください")


def yt_api_register_channel(raw_input: str = "", channel_id: str = "") -> dict:
    """Resolve channel ID & uploads playlist ID via official channels.list (1 unit on registration)."""
    api_key = _require_youtube_api_key()
    cid_direct = str(channel_id or "").strip()
    if cid_direct and re.match(r"^UC[A-Za-z0-9_-]{22}$", cid_direct):
        lookup_type, lookup_val = "id", cid_direct
    else:
        lookup_type, lookup_val = _parse_youtube_channel_input(raw_input)

    if lookup_type == "videoId":
        vinfo = yt_api_get_video_info(lookup_val, api_key)
        resolved_cid = str(vinfo.get("channelId") or "").strip()
        if not resolved_cid:
            raise RuntimeError("動画からチャンネル ID を取得できませんでした")
        lookup_type, lookup_val = "id", resolved_cid

    params = {
        "part": "snippet,contentDetails",
        lookup_type: lookup_val,
        "key": api_key,
    }
    qs = urllib.parse.urlencode(params)
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/channels?{qs}", timeout=10.0)
    CREDS.add_youtube_quota(1)
    if status != 200:
        raise RuntimeError(_yt_format_api_error(status, data))

    items = data.get("items") or []
    if not items:
        raise RuntimeError("指定された YouTube チャンネルが見つかりませんでした（@ハンドルまたは /channel/UC... をご確認ください）")

    ch = items[0]
    cid = str(ch.get("id") or "").strip()
    sn = ch.get("snippet") or {}
    cd = ch.get("contentDetails") or {}
    uploads_pid = str(((cd.get("relatedPlaylists") or {}).get("uploads")) or "").strip()
    if not uploads_pid and cid.startswith("UC"):
        uploads_pid = "UU" + cid[2:]
    handle = str(sn.get("customUrl") or "").strip()
    title = str(sn.get("title") or handle or cid).strip()
    thumbs = sn.get("thumbnails") or {}
    thumb = ""
    for k in ("default", "medium", "high"):
        if isinstance(thumbs.get(k), dict) and thumbs[k].get("url"):
            thumb = str(thumbs[k]["url"])
            break
    ch_url = f"https://www.youtube.com/{handle}" if handle.startswith("@") else f"https://www.youtube.com/channel/{cid}"
    return {
        "channelId": cid,
        "uploadsPlaylistId": uploads_pid,
        "title": title,
        "handle": handle,
        "thumbnail": thumb,
        "url": ch_url,
    }


def yt_api_find_channel_live(uploads_playlist_id: str = "", channel_id: str = "") -> dict:
    """Method A (on-click only): playlistItems.list (1 unit) + videos.list (1 unit) = 2 units total."""
    api_key = _require_youtube_api_key()
    pid = str(uploads_playlist_id or "").strip()
    cid = str(channel_id or "").strip()
    if not pid and cid.startswith("UC") and len(cid) == 24:
        pid = "UU" + cid[2:]
    if not pid:
        raise ValueError("アップロードプレイリスト ID が無効です")

    qs = urllib.parse.urlencode({
        "part": "contentDetails",
        "playlistId": pid,
        "maxResults": "10",
        "key": api_key,
    })
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/playlistItems?{qs}", timeout=10.0)
    CREDS.add_youtube_quota(1)

    if status == 404:
        return {"isLive": False, "stream": None, "message": "現在オフラインです"}
    if status != 200:
        raise RuntimeError(_yt_format_api_error(status, data))

    video_ids: list[str] = []
    for item in (data.get("items") or []):
        vid = str((item.get("contentDetails") or {}).get("videoId") or "").strip()
        if vid and vid not in video_ids:
            video_ids.append(vid)

    if not video_ids:
        return {"isLive": False, "stream": None, "message": "現在オフラインです"}

    videos = yt_api_get_videos_batch(video_ids, api_key)
    live_videos = [v for v in videos if v.get("isLive")]
    if not live_videos:
        return {"isLive": False, "stream": None, "message": "現在オフラインです"}

    live_videos.sort(key=lambda v: -int(v.get("viewerCount") or 0))
    return {
        "isLive": True,
        "stream": live_videos[0],
        "liveCount": len(live_videos),
        "message": "",
    }


def yt_api_get_video_info(video_id: str, api_key: str, force: bool = False) -> dict:
    """Call official YouTube Data API v3 videos.list (cost: 1 unit)."""
    now = time.time()
    if not force:
        with _YT_VIDEO_META_LOCK:
            cached = _YT_VIDEO_META_CACHE.get(video_id)
            if cached and (now - cached[0]) < 120.0:
                return dict(cached[1])

    qs = urllib.parse.urlencode({
        "part": "liveStreamingDetails,snippet,status",
        "id": video_id,
        "key": api_key,
    })
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/videos?{qs}", timeout=10.0)
    CREDS.add_youtube_quota(1)

    if status != 200:
        _check_daily_limit(data)
        err = ((data.get("error") or {}).get("message")) or f"HTTP {status}"
        raise RuntimeError(f"YouTube API エラー: {err}")

    items = data.get("items") or []
    if not items:
        raise RuntimeError("指定された YouTube 動画が見つかりませんでした")

    item = items[0]
    sn = item.get("snippet") or {}
    st = item.get("status") or {}
    lsd = item.get("liveStreamingDetails") or {}
    info = {
        "videoId": video_id,
        "title": sn.get("title") or "",
        "author": sn.get("channelTitle") or "",
        "channelId": sn.get("channelId") or "",
        "playableInEmbed": st.get("embeddable", True) is not False,
        "activeLiveChatId": lsd.get("activeLiveChatId") or "",
        "ended": bool(lsd.get("actualEndTime")),
    }
    with _YT_VIDEO_META_LOCK:
        if len(_YT_VIDEO_META_CACHE) > 200:
            oldest = sorted(_YT_VIDEO_META_CACHE.items(), key=lambda kv: kv[1][0])[:60]
            for k, _ in oldest:
                _YT_VIDEO_META_CACHE.pop(k, None)
        _YT_VIDEO_META_CACHE[video_id] = (now, info)
    return info


def yt_api_validate_key(api_key: str) -> tuple[bool, str]:
    """Quick 1-unit sanity check using official videos.list."""
    key = api_key.strip()
    if not key:
        return True, ""
    qs = urllib.parse.urlencode({"part": "id", "id": "dQw4w9WgXcQ", "key": key})
    status, data = _http_request_json(f"{YOUTUBE_API_BASE}/videos?{qs}", timeout=8.0)
    CREDS.add_youtube_quota(1)
    if status == 200:
        return True, ""
    err = ((data.get("error") or {}).get("message")) or f"HTTP {status}"
    return False, err


# ---------------------------------------------------------------------------
# Pure Local URL Parser (ZERO HTML scraping)
# ---------------------------------------------------------------------------

def parse_stream_input(raw_input: str) -> dict:
    s = raw_input.strip()
    if not s:
        raise ValueError("YouTube 動画URL または Twitch URL / チャンネル名を入力してください")

    if s.startswith("@"):
        raise ValueError("YouTube は配信の動画URL（youtube.com/watch?v=... または youtu.be/...）を直接入力してください")

    if re.match(r"^(www\.|m\.)?(twitch\.tv|youtube\.com|youtu\.be)/", s, re.IGNORECASE):
        s = "https://" + s

    parsed = urllib.parse.urlparse(s)
    host = (parsed.hostname or "").lower()

    # Twitch URL
    if host in ("twitch.tv", "www.twitch.tv", "m.twitch.tv", "player.twitch.tv"):
        qs = urllib.parse.parse_qs(parsed.query)
        if "channel" in qs and qs["channel"]:
            ch = qs["channel"][0].strip().lower()
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if not parts:
                raise ValueError("Twitch のチャンネル名が URL に含まれていません")
            ch = parts[1].lower() if (parts[0].lower() == "popout" and len(parts) >= 2) else parts[0].lower()
        ch = re.sub(r"[^a-z0-9_]", "", ch)
        if not ch:
            raise ValueError("無効な Twitch チャンネル名です")
        return {
            "platform": "twitch",
            "target": ch,
            "channel": ch,
            "title": ch,
            "author": ch,
            "playableInEmbed": True,
            "url": f"https://www.twitch.tv/{ch}",
        }

    # YouTube direct video URL only (zero channel/HTML scraping)
    if host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"):
        video_id = None
        if host == "youtu.be":
            parts = [p for p in parsed.path.split("/") if p]
            if parts:
                video_id = parts[0]
        else:
            qs = urllib.parse.parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                video_id = qs["v"][0]
            else:
                m = re.match(r"^/(?:live|embed|shorts)/([A-Za-z0-9_-]{11})", parsed.path)
                if m:
                    video_id = m.group(1)

        if not video_id or not re.match(r"^[A-Za-z0-9_-]{11}$", video_id):
            raise ValueError("YouTube は配信の動画URL（youtube.com/watch?v=... または youtu.be/...）を直接入力してください")
        return _build_youtube_stream_result(video_id)

    if s.lower().startswith("yt:"):
        vid = s[3:].strip()
        if re.match(r"^[A-Za-z0-9_-]{11}$", vid):
            return _build_youtube_stream_result(vid)
        raise ValueError("YouTube 動画 ID は 11 文字で指定してください")

    # Plain Twitch channel name
    if re.match(r"^[A-Za-z0-9_]{2,30}$", s):
        ch = s.lower()
        return {
            "platform": "twitch",
            "target": ch,
            "channel": ch,
            "title": ch,
            "author": ch,
            "playableInEmbed": True,
            "url": f"https://www.twitch.tv/{ch}",
        }

    raise ValueError("YouTube 動画URL（watch?v=...）または Twitch URL / チャンネル名を入力してください")


def _build_youtube_stream_result(video_id: str) -> dict:
    title = ""
    author = ""
    playable = True
    api_key, _ = CREDS.get_youtube_config()
    if api_key:
        try:
            meta = yt_api_get_video_info(video_id, api_key)
            title = meta["title"]
            author = meta["author"]
            playable = meta["playableInEmbed"]
        except Exception:
            pass
    return {
        "platform": "youtube",
        "target": video_id,
        "channel": "",
        "title": title,
        "author": author,
        "playableInEmbed": playable,
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }


# ---------------------------------------------------------------------------
# Twitch IRC tag parser (official IRCv3 tags)
# ---------------------------------------------------------------------------

def unescape_irc_tag(v: str) -> str:
    out = []
    i = 0
    n = len(v)
    while i < n:
        if v[i] == "\\" and i + 1 < n:
            nxt = v[i + 1]
            out.append({"s": " ", ":": ";", "r": "\r", "n": "\n", "\\": "\\"}.get(nxt, nxt))
            i += 2
        else:
            out.append(v[i])
            i += 1
    return "".join(out)


def parse_twitch_emotes(emotes_tag: str, text: str) -> list[dict]:
    if not emotes_tag:
        return [{"t": "text", "v": text}]
    spans = []
    for entry in emotes_tag.split("/"):
        if ":" not in entry:
            continue
        em_id, positions = entry.split(":", 1)
        for pos in positions.split(","):
            if "-" not in pos:
                continue
            try:
                s_idx, e_idx = pos.split("-", 1)
                spans.append((int(s_idx), int(e_idx), em_id))
            except ValueError:
                continue
    if not spans:
        return [{"t": "text", "v": text}]
    spans.sort(key=lambda x: x[0])
    segs = []
    cursor = 0
    tlen = len(text)
    for s_idx, e_idx, em_id in spans:
        if s_idx < cursor or s_idx >= tlen:
            continue
        if s_idx > cursor:
            segs.append({"t": "text", "v": text[cursor:s_idx]})
        alt = text[s_idx:min(e_idx + 1, tlen)]
        segs.append({
            "t": "img",
            "url": f"https://static-cdn.jtvnw.net/emoticons/v2/{em_id}/default/dark/1.0",
            "alt": alt,
        })
        cursor = e_idx + 1
    if cursor < tlen:
        segs.append({"t": "text", "v": text[cursor:]})
    return segs


# ---------------------------------------------------------------------------
# Official Chat Workers (Twitch Authenticated IRC & YouTube Data API v3)
# ---------------------------------------------------------------------------

class ChatChannelWorker:
    def __init__(self, platform: str, target: str):
        self.platform = platform
        self.target = target
        self.key = f"{platform}:{target}"
        self.lock = threading.Lock()
        self.subscribers: set[queue.Queue] = set()
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.status = "connecting"
        self.status_msg = "接続中"
        self.last_meta: dict | None = None
        self._active_grpc_call = None
        self.thread = threading.Thread(target=self._run, name=f"chat-{self.key}", daemon=True)
        self.thread.start()

    def subscribe(self, shared_q: queue.Queue | None = None) -> queue.Queue:
        q = shared_q if shared_q is not None else queue.Queue(maxsize=250)
        with self.lock:
            self.subscribers.add(q)
            st, msg, meta = self.status, self.status_msg, self.last_meta
        self._put_safe(q, {"key": self.key, "type": "status", "status": st, "message": msg})
        if meta:
            self._put_safe(q, dict(meta))
        return q

    def unsubscribe(self, q: queue.Queue) -> int:
        with self.lock:
            self.subscribers.discard(q)
            return len(self.subscribers)

    def _cancel_active_grpc(self):
        with self.lock:
            call = self._active_grpc_call
        if call is not None:
            try:
                call.cancel()
            except Exception:
                pass

    def stop(self):
        self.stop_event.set()
        self.wake_event.set()
        self._cancel_active_grpc()

    def wake(self):
        self.wake_event.set()
        self._cancel_active_grpc()

    def _put_safe(self, q: queue.Queue, event: dict):
        try:
            q.put_nowait(event)
        except queue.Full:
            try:
                q.get_nowait()
                q.put_nowait(event)
            except Exception:
                pass

    def broadcast(self, event: dict):
        if "key" not in event:
            event = dict(event, key=self.key)
        with self.lock:
            subs = list(self.subscribers)
        for q in subs:
            self._put_safe(q, event)

    def set_status(self, status: str, message: str):
        with self.lock:
            self.status = status
            self.status_msg = message
        self.broadcast({"key": self.key, "type": "status", "status": status, "message": message})

    def _run(self):
        if self.platform == "twitch":
            self._run_twitch_auth_irc()
        elif self.platform == "youtube":
            self._run_youtube_official_api()
        else:
            self.set_status("error", "未対応")

    def _run_twitch_auth_irc(self):
        """Official Authenticated Twitch IRC (chat:read via user OAuth token)."""
        channel = self.target.lower()
        backoff = 2.0

        while not self.stop_event.is_set():
            self.wake_event.clear()
            login, access_token = twitch_refresh_token_if_needed(force=False)
            if not login or not access_token:
                self.set_status("auth_required", "Twitch ログインが必要です（右上の API連携 から設定）")
                self.wake_event.wait(30.0)
                continue

            sock = None
            auth_failed = False
            try:
                self.set_status("connecting", "Twitch チャット接続中")
                ctx = ssl.create_default_context()
                raw_sock = socket.create_connection((TWITCH_IRC_HOST, TWITCH_IRC_PORT), timeout=15)
                sock = ctx.wrap_socket(raw_sock, server_hostname=TWITCH_IRC_HOST)
                sock.settimeout(2.0)

                init_cmds = (
                    "CAP REQ :twitch.tv/tags twitch.tv/commands\r\n"
                    f"PASS oauth:{access_token}\r\n"
                    f"NICK {login}\r\n"
                    f"JOIN #{channel}\r\n"
                )
                sock.sendall(init_cmds.encode("utf-8"))

                buf = ""
                joined = False
                last_rx = time.time()
                backoff = 2.0

                while not self.stop_event.is_set() and not self.wake_event.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        if time.time() - last_rx > 90.0:
                            break
                        continue
                    if not chunk:
                        break
                    last_rx = time.time()
                    buf += chunk.decode("utf-8", errors="replace")
                    while "\r\n" in buf:
                        line, buf = buf.split("\r\n", 1)
                        if not line:
                            continue
                        if line.startswith("PING"):
                            sock.sendall(("PONG" + line[4:] + "\r\n").encode("utf-8"))
                            continue
                        if "NOTICE * :Login authentication failed" in line or "NOTICE * :Improperly formatted auth" in line:
                            auth_failed = True
                            break
                        if not joined and (f"JOIN #{channel}" in line or " 353 " in line or " 001 " in line):
                            joined = True
                            self.set_status("connected", "接続済")
                        if " PRIVMSG #" in line:
                            self._handle_twitch_privmsg(line)
                    if auth_failed:
                        break

                if auth_failed:
                    # Try one OAuth token refresh before asking user to log in again
                    new_login, new_tok = twitch_refresh_token_if_needed(force=True, rejected_token=access_token)
                    if not new_login or not new_tok:
                        self.set_status("auth_required", "Twitch 認証が切れました（API連携から再ログイン）")
                        self.wake_event.wait(30.0)
                    continue
            except Exception:
                if not self.stop_event.is_set() and not self.wake_event.is_set():
                    self.set_status("reconnecting", "再接続中")
                    self.wake_event.wait(backoff)
                    backoff = min(backoff * 1.5, 15.0)
            finally:
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass

    def _handle_twitch_privmsg(self, line: str):
        tags = {}
        rest = line
        if rest.startswith("@"):
            tag_str, rest = rest[1:].split(" ", 1)
            for kv in tag_str.split(";"):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    tags[k] = unescape_irc_tag(v)
        m = re.match(r"^:([^!\s]+)![^\s]+\s+PRIVMSG\s+#[^\s]+\s+:(.*)$", rest)
        if not m:
            return
        nick = m.group(1)
        text = m.group(2)
        if text.startswith("\x01ACTION ") and text.endswith("\x01"):
            text = text[8:-1]
        if not text.strip():
            return
        author = tags.get("display-name") or nick
        color = tags.get("color") or ""
        msg_id = tags.get("id") or f"tw-{time.time_ns()}"
        bits = tags.get("bits") or ""
        paid = {"amount": f"{bits} Bits", "bg": "#9146ff"} if bits else None
        segs = parse_twitch_emotes(tags.get("emotes", ""), text)
        self.broadcast({
            "key": self.key,
            "type": "chat",
            "id": msg_id,
            "platform": "twitch",
            "author": author,
            "color": color,
            "text": text,
            "segments": segs,
            "paid": paid,
            "delayMs": 0,
        })

    def _run_youtube_official_api(self):
        """Official YouTube Data API v3 live chat (gRPC streamList with REST polling fallback)."""
        video_id = self.target
        seen_ids: deque[str] = deque(maxlen=400)
        seen_set: set[str] = set()
        backoff = 4.0
        grpc_fallback_active = False
        idle_delay = 30
        force_metadata = False

        while not self.stop_event.is_set():
            was_woken = self.wake_event.is_set()
            self.wake_event.clear()
            if was_woken:
                grpc_fallback_active = False
                idle_delay = 30
                force_metadata = False

            api_key, poll_min_sec = CREDS.get_youtube_config()
            if not api_key:
                self.set_status("auth_required", "YouTube API キーが必要です（右上の API連携 から設定）")
                self.wake_event.wait(30.0)
                continue

            try:
                self.set_status("connecting", "YouTube チャット接続中")
                meta = yt_api_get_video_info(video_id, api_key, force=force_metadata)
                if self.stop_event.is_set() or self.wake_event.is_set():
                    continue
                force_metadata = False
                meta_ev = {
                    "key": self.key,
                    "type": "meta",
                    "title": meta.get("title") or "",
                    "author": meta.get("author") or "",
                    "playableInEmbed": meta.get("playableInEmbed", True) is not False,
                }
                with self.lock:
                    self.last_meta = meta_ev
                self.broadcast(meta_ev)
                live_chat_id = meta.get("activeLiveChatId") or ""
                if meta.get("ended"):
                    self.set_status("error", "配信終了")
                    self.wake_event.wait()
                    continue
                if not live_chat_id:
                    self.set_status("connecting", f"チャット待機中（{idle_delay}秒後に再確認）")
                    self.wake_event.wait(idle_delay)
                    idle_delay = min(idle_delay * 2, 300)
                    force_metadata = True
                    continue
                idle_delay = 30

                # 1. Preferred realtime mode: official gRPC liveChatMessages.streamList
                if poll_min_sec == 0 and not grpc_fallback_active:
                    outcome = self._run_youtube_grpc_stream_loop(live_chat_id, seen_ids, seen_set)
                    if outcome == "stop":
                        continue
                    if outcome == "quota":
                        raise YouTubeDailyLimit("YouTube API の日次上限に達しました")
                    if outcome == "ended":
                        self.set_status("error", "ライブチャット終了")
                        self.wake_event.wait()
                        continue
                    if outcome == "fallback":
                        grpc_fallback_active = True

                # 2. Scheduled polling mode (10s / 15s) or automatic REST fallback
                _, poll_min_sec = CREDS.get_youtube_config()
                rest_interval_sec = poll_min_sec if poll_min_sec >= 10 else 10
                status_label = (
                    "接続済（自動フォールバック）"
                    if grpc_fallback_active
                    else f"接続済（{rest_interval_sec}秒間隔）"
                )
                self.set_status("connected", status_label)

                page_token = ""
                first_poll = True
                prev_server_ts: float | None = None
                prev_poll_mono: float | None = None

                while not self.stop_event.is_set() and not self.wake_event.is_set():
                    cur_key, cur_poll = CREDS.get_youtube_config()
                    if not cur_key:
                        break
                    if cur_poll == 0 and not grpc_fallback_active:
                        break
                    effective_poll_sec = cur_poll if cur_poll >= 10 else 10
                    params = {
                        "liveChatId": live_chat_id,
                        "part": "snippet,authorDetails",
                        "maxResults": "200",
                        "key": cur_key,
                    }
                    if page_token:
                        params["pageToken"] = page_token
                    url = f"{YOUTUBE_API_BASE}/liveChat/messages?{urllib.parse.urlencode(params)}"
                    status, resp, srv_date_ts = _http_request_json_with_date(url, timeout=12.0)
                    now_mono = time.monotonic()
                    curr_server_ts = srv_date_ts if srv_date_ts is not None else time.time()
                    CREDS.add_youtube_quota(5)

                    if status != 200:
                        err_info = resp.get("error") or {}
                        err_msg = err_info.get("message") or f"HTTP {status}"
                        reasons = [e.get("reason", "") for e in (err_info.get("errors") or [])]
                        _check_daily_limit(resp)
                        if "liveChatEnded" in reasons:
                            self.set_status("error", "ライブチャット終了")
                            self.wake_event.wait()
                            break
                        if "liveChatDisabled" in reasons or status == 404:
                            self.set_status("error", "チャットを利用できません（5分後に再確認）")
                            force_metadata = True
                            self.wake_event.wait(300)
                            break
                        raise RuntimeError(err_msg)

                    if resp.get("offlineAt"):
                        self.set_status("error", "ライブチャット終了")
                        self.wake_event.wait()
                        break
                    backoff = 4.0
                    items = resp.get("items") or []
                    next_token = resp.get("nextPageToken") or ""
                    api_interval_ms = int(resp.get("pollingIntervalMillis") or 5000)
                    wait_ms = max(api_interval_ms, effective_poll_sec * 1000)

                    new_msgs = []
                    batch_pubs: list[float] = []
                    for item in items:
                        pub_ts = _parse_iso_timestamp((item.get("snippet") or {}).get("publishedAt"))
                        if pub_ts is not None:
                            batch_pubs.append(pub_ts)
                        mid = str(item.get("id") or "")
                        if not mid or mid in seen_set:
                            continue
                        if len(seen_ids) == seen_ids.maxlen:
                            old = seen_ids.popleft()
                            seen_set.discard(old)
                        seen_ids.append(mid)
                        seen_set.add(mid)

                        if first_poll:
                            continue  # Skip backlog on initial fetch so only fresh live comments scroll
                        parsed_msg = self._parse_yt_official_item(item, pub_ts=pub_ts)
                        if parsed_msg:
                            new_msgs.append(parsed_msg)

                    elapsed_sec = (now_mono - prev_poll_mono) if prev_poll_mono is not None else (wait_ms / 1000.0)
                    if not first_poll and new_msgs:
                        delays = compute_youtube_batch_delays(
                            new_msgs,
                            wait_ms=wait_ms,
                            prev_server_ts=prev_server_ts,
                            curr_server_ts=curr_server_ts,
                            elapsed_sec=elapsed_sec,
                        )
                        for ev, d_ms in zip(new_msgs, delays):
                            ev.pop("_pub_ts", None)
                            ev["delayMs"] = d_ms
                            self.broadcast(ev)

                    first_poll = False
                    prev_server_ts = max([curr_server_ts] + batch_pubs) if batch_pubs else curr_server_ts
                    prev_poll_mono = now_mono

                    if next_token:
                        page_token = next_token
                    if self.wake_event.wait(wait_ms / 1000.0):
                        break

            except YouTubeDailyLimit:
                self.set_status("error", "YouTube API の日次上限に到達。太平洋時間の翌日0時に再開します")
                now = datetime.datetime.now(PACIFIC)
                tomorrow = now.date() + datetime.timedelta(days=1)
                reset = datetime.datetime.combine(tomorrow, datetime.time(), PACIFIC)
                self.wake_event.wait(max(1, reset.timestamp() - now.timestamp() + 5))
            except Exception as e:
                if not self.stop_event.is_set() and not self.wake_event.is_set():
                    self.set_status("reconnecting", f"再接続中 ({str(e)[:60]})")
                    self.wake_event.wait(backoff)
                    backoff = min(backoff * 2, 300.0)

    def _run_youtube_grpc_stream_loop(
        self,
        live_chat_id: str,
        seen_ids: deque[str],
        seen_set: set[str],
    ) -> str:
        """Stream live chat messages via official YouTube gRPC V3DataLiveChatMessageService.StreamList.

        Returns one of: "stop" | "quota" | "ended" | "fallback".
        """
        client = YT_GRPC.get_client()
        if client is None:
            return "fallback"
        grpc_mod, pb2_mod, stub = client

        self.set_status("connected", "接続済（リアルタイム）")
        page_token = ""
        first_frame = True
        got_any_frame = False
        consec_transport_errs = 0
        consec_fast_closes = 0

        while not self.stop_event.is_set() and not self.wake_event.is_set():
            cur_key, cur_poll = CREDS.get_youtube_config()
            if not cur_key or cur_poll != 0:
                return "stop"

            req_kwargs = {
                "live_chat_id": live_chat_id,
                "part": ["id", "snippet", "authorDetails"],
                "max_results": 200,
            }
            if page_token:
                req_kwargs["page_token"] = page_token
            request = pb2_mod.LiveChatMessageListRequest(**req_kwargs)
            metadata = (("x-goog-api-key", cur_key),)

            stream_start = time.monotonic()
            call = None
            try:
                # Reuse a healthy stream instead of reconnecting every 35 seconds.
                call = stub.StreamList(request, metadata=metadata, timeout=1800.0)
                with self.lock:
                    self._active_grpc_call = call
                if self.stop_event.is_set() or self.wake_event.is_set():
                    call.cancel()
                    return "stop"
                CREDS.add_youtube_quota(5)

                for resp in call:
                    if self.stop_event.is_set() or self.wake_event.is_set():
                        return "stop"
                    got_any_frame = True
                    consec_transport_errs = 0

                    if resp.next_page_token:
                        page_token = resp.next_page_token
                    if resp.offline_at:
                        return "ended"

                    new_msgs = []
                    chat_ended = False
                    for item in resp.items:
                        sn = item.snippet
                        if sn.type == 4:  # CHAT_ENDED_EVENT
                            chat_ended = True
                            continue
                        mid = str(item.id or "")
                        if not mid or mid in seen_set:
                            continue
                        if len(seen_ids) == seen_ids.maxlen:
                            old = seen_ids.popleft()
                            seen_set.discard(old)
                        seen_ids.append(mid)
                        seen_set.add(mid)

                        if first_frame:
                            continue  # Skip initial backlog so only live messages scroll
                        pub_ts = _parse_iso_timestamp(sn.published_at)
                        parsed_msg = self._parse_yt_grpc_item(item, pub_ts=pub_ts)
                        if parsed_msg:
                            new_msgs.append(parsed_msg)

                    first_frame = False
                    if new_msgs:
                        delays = compute_youtube_stream_chunk_delays(new_msgs)
                        for ev, d_ms in zip(new_msgs, delays):
                            ev.pop("_pub_ts", None)
                            ev["delayMs"] = d_ms
                            self.broadcast(ev)

                    if chat_ended:
                        return "ended"

            except grpc_mod.RpcError as rpc_err:
                if self.stop_event.is_set() or self.wake_event.is_set():
                    return "stop"
                code = rpc_err.code()
                details = str(rpc_err.details() or "")
                low_details = details.lower()

                if "quotaexceeded" in low_details or ("daily" in low_details and "quota" in low_details):
                    return "quota"
                if code == grpc_mod.StatusCode.RESOURCE_EXHAUSTED or "quota" in low_details:
                    self.set_status("reconnecting", "YouTube API の制限により5分後に再試行します")
                    self.wake_event.wait(300)
                    return "stop"
                if code in (grpc_mod.StatusCode.NOT_FOUND, grpc_mod.StatusCode.FAILED_PRECONDITION):
                    if "ended" in low_details or "offline" in low_details:
                        return "ended"
                    self.set_status("reconnecting", "チャットを利用できません（5分後に再確認）")
                    self.wake_event.wait(300)
                    return "stop"
                if code in (grpc_mod.StatusCode.PERMISSION_DENIED, grpc_mod.StatusCode.UNAUTHENTICATED) and "key" in low_details:
                    self.set_status("error", "YouTube API キーを確認してください（5分後に再試行）")
                    self.wake_event.wait(300.0)
                    return "stop"

                consec_transport_errs += 1
                if (not got_any_frame and consec_transport_errs >= 2) or consec_transport_errs >= 4:
                    return "fallback"
                if self.wake_event.wait(min(2.0 * consec_transport_errs, 6.0)):
                    return "stop"
                continue
            except Exception:
                if self.stop_event.is_set() or self.wake_event.is_set():
                    return "stop"
                consec_transport_errs += 1
                if (not got_any_frame and consec_transport_errs >= 2) or consec_transport_errs >= 4:
                    return "fallback"
                if self.wake_event.wait(min(2.0 * consec_transport_errs, 6.0)):
                    return "stop"
                continue
            finally:
                with self.lock:
                    if self._active_grpc_call is call:
                        self._active_grpc_call = None

            # Quota protection: guard against unexpectedly rapid stream EOF loops
            dur = time.monotonic() - stream_start
            if dur < 4.0:
                consec_fast_closes += 1
                if consec_fast_closes >= 4:
                    return "fallback"
                pad = max(0.5, 4.0 - dur)
                if self.wake_event.wait(pad):
                    return "stop"
            else:
                consec_fast_closes = 0
                if self.wake_event.wait(0.15):
                    return "stop"

        return "stop"

    def _parse_yt_grpc_item(self, item, pub_ts: float | None = None) -> dict | None:
        """Parse a protobuf LiveChatMessage from gRPC StreamList into our unified chat event."""
        sn = item.snippet
        au = item.author_details
        mtype = int(sn.type or 0)
        mid = str(item.id or f"yt-{time.time_ns()}")
        author = str(au.display_name or "")

        color = ""
        if au.is_chat_owner:
            color = "#ffd600"
        elif au.is_chat_moderator:
            color = "#5e84f1"
        elif au.is_chat_sponsor:
            color = "#2ba640"

        if mtype == 1:  # TEXT_MESSAGE_EVENT
            text = str(sn.display_message or sn.text_message_details.message_text or "")
            if not text.strip():
                return None
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": color,
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": None,
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype == 15:  # SUPER_CHAT_EVENT
            det = sn.super_chat_details
            amount = str(det.amount_display_string or "Super Chat")
            text = str(det.user_comment or sn.display_message or amount)
            bg = YT_SUPERCHAT_COLORS.get(int(det.tier or 7), "#d00000")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": bg,
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": {"amount": amount, "bg": bg},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype == 16:  # SUPER_STICKER_EVENT
            det = sn.super_sticker_details
            amount = str(det.amount_display_string or "Super Sticker")
            alt = str(det.super_sticker_metadata.alt_text or amount)
            bg = YT_SUPERCHAT_COLORS.get(int(det.tier or 7), "#d00000")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": bg,
                "text": alt,
                "segments": [{"t": "text", "v": alt}],
                "paid": {"amount": amount, "bg": bg},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype in (7, 17, 18):  # NEW_SPONSOR / MEMBER_MILESTONE / MEMBERSHIP_GIFTING
            fallback_txt = (
                str(sn.member_milestone_chat_details.user_comment or "")
                if mtype == 17
                else f"{author} がメンバーになりました"
            )
            text = str(sn.display_message or fallback_txt or f"{author} がメンバーになりました")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": "#2ba640",
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": {"amount": "MEMBER", "bg": "#1b7a34"},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }
        return None

    def _parse_yt_official_item(self, item: dict, pub_ts: float | None = None) -> dict | None:
        sn = item.get("snippet") or {}
        au = item.get("authorDetails") or {}
        mtype = sn.get("type") or ""
        mid = str(item.get("id") or f"yt-{time.time_ns()}")
        author = str(au.get("displayName") or "")

        color = ""
        if au.get("isChatOwner"):
            color = "#ffd600"
        elif au.get("isChatModerator"):
            color = "#5e84f1"
        elif au.get("isChatSponsor"):
            color = "#2ba640"

        if mtype == "textMessageEvent":
            text = str(sn.get("displayMessage") or (sn.get("textMessageDetails") or {}).get("messageText") or "")
            if not text.strip():
                return None
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": color,
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": None,
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype == "superChatEvent":
            det = sn.get("superChatDetails") or {}
            amount = str(det.get("amountDisplayString") or "Super Chat")
            text = str(det.get("userComment") or amount)
            bg = YT_SUPERCHAT_COLORS.get(int(det.get("tier") or 7), "#d00000")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": bg,
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": {"amount": amount, "bg": bg},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype == "superStickerEvent":
            det = sn.get("superStickerDetails") or {}
            amount = str(det.get("amountDisplayString") or "Super Sticker")
            alt = str((det.get("superStickerMetadata") or {}).get("altText") or amount)
            bg = YT_SUPERCHAT_COLORS.get(int(det.get("tier") or 7), "#d00000")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": bg,
                "text": alt,
                "segments": [{"t": "text", "v": alt}],
                "paid": {"amount": amount, "bg": bg},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }

        if mtype in ("newSponsorEvent", "memberMilestoneChatEvent"):
            text = str(sn.get("displayMessage") or f"{author} がメンバーになりました")
            return {
                "key": self.key,
                "type": "chat",
                "id": mid,
                "platform": "youtube",
                "author": author,
                "color": "#2ba640",
                "text": text,
                "segments": [{"t": "text", "v": text}],
                "paid": {"amount": "MEMBER", "bg": "#1b7a34"},
                "delayMs": 0,
                "_pub_ts": pub_ts,
            }
        return None


class ChatHub:
    def __init__(self):
        self.lock = threading.Lock()
        self.workers: dict[str, ChatChannelWorker] = {}
        self.empty_since: dict[str, float] = {}
        self.reaper = threading.Thread(target=self._reap_loop, daemon=True)
        self.reaper.start()

    def subscribe(self, platform: str, target: str, shared_q: queue.Queue | None = None) -> tuple[ChatChannelWorker, queue.Queue]:
        key = f"{platform}:{target}"
        with self.lock:
            w = self.workers.get(key)
            if w is None or w.stop_event.is_set():
                w = ChatChannelWorker(platform, target)
                self.workers[key] = w
            self.empty_since.pop(key, None)
            return w, w.subscribe(shared_q)

    def unsubscribe(self, worker: ChatChannelWorker, q: queue.Queue, *, explicit=False):
        with self.lock:
            remaining = worker.unsubscribe(q)
            if remaining or self.workers.get(worker.key) is not worker:
                return
            if not explicit or worker.platform != "youtube":
                self.empty_since[worker.key] = time.time()
                return
            self.workers.pop(worker.key)
            self.empty_since.pop(worker.key, None)
        worker.stop()

    def restart_platform(self, platform: str):
        with self.lock:
            targets = [w for w in self.workers.values() if w.platform == platform]
        for w in targets:
            w.wake()

    def stop_all(self):
        with self.lock:
            workers = list(self.workers.values())
            self.workers.clear()
        for w in workers:
            w.stop()
        YT_GRPC.close()

    def _reap_loop(self):
        while not LIFECYCLE.shutdown_event.wait(5.0):
            now = time.time()
            to_stop = []
            with self.lock:
                for key, ts in list(self.empty_since.items()):
                    if now - ts >= 15.0:
                        w = self.workers.get(key)
                        if w and len(w.subscribers) == 0:
                            to_stop.append(w)
                            self.workers.pop(key, None)
                        self.empty_since.pop(key, None)
            for w in to_stop:
                w.stop()


class LifecycleTracker:
    """Tracks connected browser windows so the app exits cleanly when all windows close."""

    def __init__(self):
        self.lock = threading.Lock()
        self.active_clients = 0
        self.ever_connected = False
        self.start_ts = time.time()
        self.last_active_ts = time.time()
        self.shutdown_event = threading.Event()

    def client_connected(self):
        with self.lock:
            self.active_clients += 1
            self.ever_connected = True
            self.last_active_ts = time.time()

    def client_disconnected(self):
        with self.lock:
            self.active_clients = max(0, self.active_clients - 1)
            self.last_active_ts = time.time()

    def should_shutdown(self, idle_grace: float = 8.0, startup_grace: float = 45.0) -> bool:
        if self.shutdown_event.is_set():
            return True
        now = time.time()
        with self.lock:
            if self.active_clients > 0:
                return False
            if self.ever_connected:
                return (now - self.last_active_ts) >= idle_grace
            return (now - self.start_ts) >= startup_grace


LIFECYCLE = LifecycleTracker()
HUB = ChatHub()
ACTIVE_PORT = 3456


# ---------------------------------------------------------------------------
# Local HTTP / RFC 6455 WebSocket / SSE Server
# ---------------------------------------------------------------------------

def ws_read_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def ws_read_frame(sock: socket.socket) -> tuple[int, bytes] | None:
    hdr = ws_read_exact(sock, 2)
    if hdr is None:
        return None
    b1, b2 = hdr[0], hdr[1]
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        ext = ws_read_exact(sock, 2)
        if ext is None:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = ws_read_exact(sock, 8)
        if ext is None:
            return None
        length = struct.unpack("!Q", ext)[0]
    if length > 65536:
        return None
    mask = ws_read_exact(sock, 4) if masked else None
    if masked and mask is None:
        return None
    payload = ws_read_exact(sock, length) if length > 0 else b""
    if payload is None:
        return None
    if masked and mask and payload:
        payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    return opcode, payload


def ws_send_frame(sock: socket.socket, lock: threading.Lock, opcode: int, data: bytes):
    b1 = 0x80 | (opcode & 0x0F)
    n = len(data)
    if n < 126:
        header = struct.pack("!BB", b1, n)
    elif n < 65536:
        header = struct.pack("!BBH", b1, 126, n)
    else:
        header = struct.pack("!BBQ", b1, 127, n)
    with lock:
        sock.sendall(header + data)


class ViewerHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 12.0

    def log_message(self, format, *args):
        pass

    def _is_allowed_host(self) -> bool:
        host = (self.headers.get("Host") or "").lower().strip()
        if not host:
            return True
        allowed = {
            f"localhost:{ACTIVE_PORT}",
            f"127.0.0.1:{ACTIVE_PORT}",
            f"[::1]:{ACTIVE_PORT}",
            "localhost",
            "127.0.0.1",
            "[::1]",
        }
        return host in allowed

    def _is_allowed_origin(self) -> bool:
        origin = (self.headers.get("Origin") or "").lower().strip()
        if not origin:
            return True
        allowed = {
            f"http://localhost:{ACTIVE_PORT}",
            f"http://127.0.0.1:{ACTIVE_PORT}",
            f"http://[::1]:{ACTIVE_PORT}",
        }
        return origin in allowed

    def _send_json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(min(length, 64_000))
        return json.loads(raw.decode("utf-8", errors="replace")) if raw else {}

    def do_GET(self):
        if not self._is_allowed_host():
            self.send_error(403, "Forbidden")
            return

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(200, {"ok": True, "app": APP_ID, "version": APP_VERSION, "port": ACTIVE_PORT, "pid": os.getpid()})
            return

        if path == "/api/lifecycle":
            self._handle_lifecycle_sse()
            return

        if path == "/api/resolve":
            raw = (qs.get("url") or [""])[0]
            try:
                info = parse_stream_input(raw)
                self._send_json(200, {"ok": True, "stream": info})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/integrations/status":
            self._send_json(200, {
                "ok": True,
                "status": CREDS.get_public_status(),
                "twitchDevice": TWITCH_AUTH_FLOW.get_state(),
            })
            return

        if path == "/api/twitch/live":
            lang = (qs.get("lang") or ["ja"])[0]
            limit_raw = (qs.get("limit") or ["30"])[0]
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            try:
                streams = twitch_helix_get_live_streams(language=lang, limit=int(limit_raw or 30), force=force)
                self._send_json(200, {"ok": True, "streams": streams})
            except TwitchAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e), "streams": []})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e), "streams": []})
            return

        if path == "/api/twitch/search":
            q = (qs.get("q") or [""])[0]
            live_only = (qs.get("live_only") or ["1"])[0] not in ("0", "false", "no")
            lang = (qs.get("lang") or ["ja"])[0]
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            try:
                streams = twitch_helix_search(q, live_only=live_only, language=lang, force=force)
                self._send_json(200, {"ok": True, "streams": streams})
            except TwitchAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e), "streams": []})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e), "streams": []})
            return

        if path == "/api/twitch/status":
            ch_raw = (qs.get("channels") or [""])[0]
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            logins = [c.strip() for c in ch_raw.split(",") if c.strip()]
            try:
                live_map = twitch_helix_get_streams_by_logins(logins, force=force)
                self._send_json(200, {"ok": True, "live": live_map})
            except TwitchAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e), "live": {}})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e), "live": {}})
            return

        if path == "/api/youtube/search":
            q = (qs.get("q") or [""])[0]
            force = (qs.get("force") or ["0"])[0] in ("1", "true", "yes")
            try:
                streams = yt_api_search_live(q, max_results=15, force=force)
                self._send_json(200, {
                    "ok": True,
                    "streams": streams,
                    "usage": CREDS.get_usage(),
                })
            except YouTubeAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e), "streams": []})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e), "streams": []})
            return

        if path == "/api/youtube/channel/live":
            pid = (qs.get("uploadsPlaylistId") or [""])[0]
            cid = (qs.get("channelId") or [""])[0]
            try:
                res = yt_api_find_channel_live(uploads_playlist_id=pid, channel_id=cid)
                self._send_json(200, {
                    "ok": True,
                    "isLive": bool(res.get("isLive")),
                    "stream": res.get("stream"),
                    "message": res.get("message") or "",
                    "usage": CREDS.get_usage(),
                })
            except YouTubeAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e)})
            except Exception as e:
                self._send_json(200, {"ok": False, "error": str(e)})
            return

        if path == "/ws/chat":
            if not self._is_allowed_origin():
                self.send_error(403, "Forbidden")
                return
            self._handle_ws()
            return

        # Serve static files
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        safe_path = os.path.normpath(os.path.join(PUBLIC_DIR, rel))
        if not safe_path.startswith(os.path.normpath(PUBLIC_DIR)) or not os.path.isfile(safe_path):
            self.send_error(404, "Not Found")
            return

        ext = os.path.splitext(safe_path)[1].lower()
        ctype = STATIC_MIME_TYPES.get(ext)
        if not ctype:
            ctype, _ = mimetypes.guess_type(safe_path)
            if not ctype:
                ctype = "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
        with open(safe_path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not self._is_allowed_host() or not self._is_allowed_origin():
            self.send_error(403, "Forbidden")
            return

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/integrations/youtube":
            try:
                body = self._read_json_body()
                api_key = body.get("apiKey") if "apiKey" in body else None
                poll_sec = body.get("pollMinSec") if "pollMinSec" in body else None
                validate = bool(body.get("validate", True))
                current_key, _ = CREDS.get_youtube_config()
                if api_key is not None and api_key.strip() and api_key.strip() != current_key and validate:
                    ok, err = yt_api_validate_key(api_key.strip())
                    if not ok:
                        self._send_json(400, {"ok": False, "error": f"APIキー検証失敗: {err}"})
                        return
                if CREDS.set_youtube_config(api_key, poll_sec):
                    if api_key is not None and api_key.strip() != current_key:
                        yt_clear_search_cache()
                    HUB.restart_platform("youtube")
                self._send_json(200, {"ok": True, "status": CREDS.get_public_status()})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/youtube/channel/register":
            try:
                body = self._read_json_body()
                raw_in = str(body.get("input") or "")
                cid = str(body.get("channelId") or "")
                ch = yt_api_register_channel(raw_input=raw_in, channel_id=cid)
                self._send_json(200, {
                    "ok": True,
                    "channel": ch,
                    "usage": CREDS.get_usage(),
                })
            except YouTubeAuthRequiredError as e:
                self._send_json(200, {"ok": False, "authRequired": True, "error": str(e)})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/open-external":
            try:
                body = self._read_json_body()
                url = open_external_url_in_default_browser(str(body.get("url") or ""))
                self._send_json(200, {"ok": True, "url": url})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/integrations/twitch/device-start":
            try:
                body = self._read_json_body()
                client_id = str(
                    body.get("clientId")
                    or CREDS.get_twitch_auth()["client_id"]
                    or TWITCH_DEFAULT_CLIENT_ID
                ).strip()
                dev_state = TWITCH_AUTH_FLOW.start(client_id)
                self._send_json(200, {"ok": True, "twitchDevice": dev_state, "status": CREDS.get_public_status()})
            except Exception as e:
                self._send_json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/integrations/twitch/device-cancel":
            TWITCH_AUTH_FLOW.cancel()
            self._send_json(200, {"ok": True, "twitchDevice": TWITCH_AUTH_FLOW.get_state()})
            return

        if path == "/api/integrations/twitch/logout":
            TWITCH_AUTH_FLOW.cancel()
            try:
                revoked = twitch_revoke_current_token()
            except CredentialError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return
            HUB.restart_platform("twitch")
            self._send_json(200, {"ok": True, "revoked": revoked, "status": CREDS.get_public_status()})
            return

        self.send_error(404, "Not Found")

    def _handle_ws(self):
        key = self.headers.get("Sec-WebSocket-Key")
        if not key or self.headers.get("Upgrade", "").lower() != "websocket":
            self.send_error(400, "WebSocket Upgrade Required")
            return

        accept = base64.b64encode(
            hashlib.sha1((key.strip() + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        resp = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        ).encode("ascii")
        self.connection.sendall(resp)
        self.close_connection = True

        sock = self.connection
        sock.settimeout(5.0)
        write_lock = threading.Lock()
        out_q: queue.Queue = queue.Queue(maxsize=400)
        subs: dict[str, ChatChannelWorker] = {}
        subs_lock = threading.Lock()
        closed = threading.Event()

        def reader_loop():
            try:
                while not closed.is_set() and not LIFECYCLE.shutdown_event.is_set():
                    try:
                        frame = ws_read_frame(sock)
                    except socket.timeout:
                        continue
                    if frame is None:
                        break
                    opcode, payload = frame
                    if opcode == 0x8:
                        try:
                            ws_send_frame(sock, write_lock, 0x8, b"")
                        except Exception:
                            pass
                        break
                    if opcode == 0x9:
                        ws_send_frame(sock, write_lock, 0xA, payload)
                        continue
                    if opcode == 0xA:
                        continue
                    if opcode == 0x1:
                        try:
                            msg = json.loads(payload.decode("utf-8", errors="replace"))
                        except Exception:
                            continue
                        op = msg.get("op")
                        if op == "ping":
                            ws_send_frame(sock, write_lock, 0x1, b'{"type":"pong"}')
                        elif op == "sub":
                            pf = str(msg.get("platform", "")).lower()
                            tg = str(msg.get("target", "")).strip()
                            if pf == "twitch":
                                tg = tg.lower()
                            if pf in ("twitch", "youtube") and tg:
                                ck = f"{pf}:{tg}"
                                with subs_lock:
                                    if ck not in subs:
                                        w, _ = HUB.subscribe(pf, tg, shared_q=out_q)
                                        subs[ck] = w
                                    else:
                                        w = subs[ck]
                                        with w.lock:
                                            st, sm = w.status, w.status_msg
                                        w._put_safe(out_q, {"key": ck, "type": "status", "status": st, "message": sm})
                        elif op == "unsub":
                            ck = str(msg.get("key", ""))
                            with subs_lock:
                                w = subs.pop(ck, None)
                            if w:
                                HUB.unsubscribe(w, out_q, explicit=True)
            except Exception:
                pass
            finally:
                closed.set()
                try:
                    out_q.put_nowait(None)
                except Exception:
                    pass

        rt = threading.Thread(target=reader_loop, daemon=True)
        rt.start()

        last_hb = time.time()
        try:
            while not closed.is_set() and not LIFECYCLE.shutdown_event.is_set():
                try:
                    event = out_q.get(timeout=2.0)
                except queue.Empty:
                    now = time.time()
                    if now - last_hb >= 20.0:
                        ws_send_frame(sock, write_lock, 0x9, b"hb")
                        last_hb = now
                    continue
                if event is None:
                    break
                ws_send_frame(
                    sock,
                    write_lock,
                    0x1,
                    json.dumps(event, ensure_ascii=False).encode("utf-8"),
                )
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            closed.set()
            with subs_lock:
                items = list(subs.values())
                subs.clear()
            for w in items:
                HUB.unsubscribe(w, out_q)
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass

    def _handle_lifecycle_sse(self):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        LIFECYCLE.client_connected()
        last_ping = time.time()
        try:
            self.wfile.write(b": alive\n\n")
            self.wfile.flush()
            while not LIFECYCLE.shutdown_event.is_set():
                rlist, _, elist = select.select([self.connection], [], [self.connection], 1.0)
                if elist:
                    break
                if rlist:
                    try:
                        peek = self.connection.recv(1, socket.MSG_PEEK)
                        if not peek:
                            break
                    except OSError:
                        break
                now = time.time()
                if now - last_ping >= 15.0:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = now
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            LIFECYCLE.client_disconnected()


class ReusableThreadingHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = (sys.platform != "win32")
    daemon_threads = True

    def server_bind(self):
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()


class ReusableThreadingHTTPServerV6(ReusableThreadingHTTPServer):
    address_family = socket.AF_INET6


def _is_loopback_port_active(port: int) -> bool:
    if port <= 0:
        return False
    for fam, addr in ((socket.AF_INET, (HOST_V4, port)), (socket.AF_INET6, (HOST_V6, port, 0, 0))):
        s = None
        try:
            s = socket.socket(fam, socket.SOCK_STREAM)
            s.settimeout(0.08)
            if s.connect_ex(addr) == 0:
                return True
        except OSError:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
    return False


def start_servers(preferred_port: int = 3456) -> tuple[int, list]:
    global ACTIVE_PORT
    candidates = [preferred_port] + list(range(preferred_port + 1, preferred_port + 21)) + [0]
    addr_in_use = {errno.EADDRINUSE, errno.EACCES, 10048, 10013}

    for port in candidates:
        if port != 0 and _is_loopback_port_active(port):
            continue
        srv4 = None
        srv6 = None
        try:
            srv4 = ReusableThreadingHTTPServer((HOST_V4, port), ViewerHandler)
            chosen_port = srv4.server_address[1]
        except OSError:
            continue

        try:
            srv6 = ReusableThreadingHTTPServerV6((HOST_V6, chosen_port), ViewerHandler)
        except OSError as e:
            err_code = getattr(e, "winerror", None) or getattr(e, "errno", None)
            if err_code in addr_in_use and port != 0:
                try:
                    srv4.server_close()
                except Exception:
                    pass
                continue
            srv6 = None

        ACTIVE_PORT = chosen_port
        servers = [srv4]
        threading.Thread(target=srv4.serve_forever, daemon=True).start()
        if srv6 is not None:
            servers.append(srv6)
            threading.Thread(target=srv6.serve_forever, daemon=True).start()
        return chosen_port, servers

    raise RuntimeError("ローカルポートの確保に失敗しました")
