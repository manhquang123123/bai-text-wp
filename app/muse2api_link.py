"""Nối với muse2api (thư mục muse2api/ trong tool) để viết chữ và làm ảnh
4:5 bằng acc Muse.

Tool tự bật nó chạy ẩn (không mở cửa sổ, log ở data/muse2api.log), tắt tool
thì nó tắt theo, và gọi nó qua API nội bộ. Cổng + key đọc từ
file .env trong thư mục muse2api ngay lúc dùng (không lưu vào DB, không đồng
bộ S3, không in ra log). data/muse2api.json (không bắt buộc) trỏ sang một
thư mục muse2api khác."""

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import threading
import time

import requests

import paths

CONFIG_NAME = "muse2api.json"
BUNDLED_NAME = "muse2api"      # bản nằm trong thư mục tool
FOLDER_NAMES = ("muse2api-base", "muse2api", "muse-studio")
DEFAULT_PORT = 18620
CHAT_TIMEOUT = 600      # giây cho 1 lần viết chữ (muse2api tự thử đổi acc)
START_WAIT = 120        # giây chờ muse2api lên sau khi bật
RESPAWN_GAP = 90        # vừa bật xong thì chưa bật thêm lần nữa

_lock = threading.Lock()
_last_spawn = 0.0
_proc = None            # muse2api do tool này bật
_job = None             # Windows Job Object: tool tắt là muse2api tắt theo
LOG_NAME = "muse2api.log"
LOG_MAX = 5 * 1024 * 1024
_session = requests.Session()
_session.trust_env = False      # gọi 127.0.0.1, không đi qua proxy hệ thống


# ---------------- Cấu hình ----------------

def _config_path():
    return paths.data_path(CONFIG_NAME)


def saved_dir():
    try:
        with open(_config_path(), encoding="utf-8") as f:
            return str(json.load(f).get("dir") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def _is_muse_dir(folder):
    return bool(folder) and all(
        os.path.isfile(os.path.join(folder, n)) for n in ("app.py", "engine.py"))


def find_dir():
    """Thư mục muse2api: đường dẫn đã lưu; chưa lưu thì dùng bản nằm trong
    tool, không có nữa mới tìm thư mục cạnh tool. Không thấy -> ''."""
    folder = saved_dir()
    if folder:
        return folder if _is_muse_dir(folder) else ""
    parent = os.path.dirname(paths.BASE_DIR)
    for cand in ([os.path.join(paths.BASE_DIR, BUNDLED_NAME)]
                 + [os.path.join(parent, n) for n in FOLDER_NAMES]):
        if _is_muse_dir(cand):
            return cand
    return ""


def _layout(folder):
    """layout.py của bản muse2api đó (nói .env nằm đâu); không có thì None."""
    path = os.path.join(folder, "layout.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("muse2api_layout", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_env(folder):
    out = {}
    mod = _layout(folder)
    path = mod.env_path(folder) if mod else os.path.join(folder, ".env")
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#") or "=" not in s:
                    continue
                k, v = s.split("=", 1)
                out[k.strip()] = v.strip().strip("'\"")
    except OSError:
        pass
    return out


def _conn():
    """(thư mục, cổng, key)."""
    folder = find_dir()
    env = _read_env(folder) if folder else {}
    try:
        port = int(env.get("MUSE2API_PORT") or DEFAULT_PORT)
    except ValueError:
        port = DEFAULT_PORT
    return folder, port, env.get("MUSE2API_KEY", "")


def _base(port):
    return f"http://127.0.0.1:{port}"


def _headers(key):
    return {"Authorization": "Bearer " + key} if key else {}


def _health(port):
    try:
        r = _session.get(_base(port) + "/healthz", timeout=3)
        data = r.json()
        return data if r.status_code == 200 and data.get("status") == "ok" else None
    except (requests.RequestException, ValueError, AttributeError):
        return None


def _alive(port):
    return _health(port) is not None


def _dir_id(folder):
    path = os.path.normcase(os.path.realpath(folder))
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:12]




# ---------------- Trạng thái + tự bật ----------------

def status():
    folder, port, key = _conn()
    out = {"saved_dir": saved_dir(), "dir": folder, "found": bool(folder),
           "port": port, "running": False, "key_ok": False, "accounts": 0,
           "starting": False, "other_copy": False, "base_url": _base(port)}
    if not folder:
        return out
    health = _health(port)
    out["running"] = health is not None
    if out["running"]:
        # đang chạy nhưng không phải bản trong thư mục tool đang dùng
        out["other_copy"] = health.get("app") != _dir_id(folder)
    if not out["running"]:
        out["starting"] = time.time() - _last_spawn < RESPAWN_GAP
        return out
    try:
        r = _session.get(_base(port) + "/readyz", timeout=5)
        out["accounts"] = int(r.json().get("accounts") or 0)
        r = _session.get(_base(port) + "/v1/models", headers=_headers(key),
                         timeout=5)
        out["key_ok"] = r.status_code == 200
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        pass
    return out


def _tie_to_tool(proc):
    """Windows: cho muse2api (cùng trình duyệt ẩn nó mở) vào 1 Job Object
    do tool giữ. Tool tắt bằng cách nào (đóng cửa sổ, Ctrl+C, bị kill) thì
    Windows cũng tắt hết các tiến trình trong job. Trả về True nếu gắn được."""
    global _job
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", Basic),
                    ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    if _job is None:
        job = k32.CreateJobObjectW(None, None)
        if not job:
            return False
        info = Extended()
        info.BasicLimitInformation.LimitFlags = 0x2000   # KILL_ON_JOB_CLOSE
        if not k32.SetInformationJobObject(job, 9, ctypes.byref(info),
                                           ctypes.sizeof(info)):
            return False
        _job = job      # không đóng: Windows tự đóng khi tool thoát
    return bool(k32.AssignProcessToJobObject(_job, int(proc._handle)))


def log_path():
    return paths.data_path(LOG_NAME)


def _open_log():
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    path = log_path()
    try:
        if os.path.getsize(path) > LOG_MAX:
            os.replace(path, path + ".1")
    except OSError:
        pass
    return open(path, "ab")


def _spawn(folder, port):
    """Chạy muse2api ẩn, log ghi vào data/muse2api.log, tắt cùng tool."""
    global _proc
    sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    python = os.path.join(folder, "venv", *sub)
    if not os.path.isfile(python):
        return ("chưa cài thư viện cho muse2api — tắt tool rồi mở lại bằng "
                "Chay_WebAppWindows.bat (macOS: Chay_WebAppMacOS.command) "
                "để tự cài")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("MUSE2API_")}
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    try:
        with _open_log() as log:
            log.write(("\n===== bật lúc %s =====\n"
                       % time.strftime("%Y-%m-%d %H:%M:%S")).encode("utf-8"))
            log.flush()
            _proc = subprocess.Popen(
                [python, "-m", "uvicorn", "app:app", "--host", "127.0.0.1",
                 "--port", str(port), "--no-use-colors", "--no-access-log"],
                cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        return f"không bật được muse2api: {e}"
    if os.name == "nt" and not _tie_to_tool(_proc):
        print("  Lưu ý: không gắn được muse2api vào tool, tắt tool thì nó "
              "vẫn chạy ngầm.")
    return None


def ensure_running(wait=START_WAIT):
    """Bật muse2api nếu chưa chạy, chờ tối đa `wait` giây. Trả về lỗi
    (str) hoặc None nếu đã chạy (wait=0: chỉ bật rồi trả về ngay)."""
    global _last_spawn
    folder, port, _key = _conn()
    if not folder:
        return "không thấy thư mục muse2api trong thư mục tool"
    with _lock:
        if _alive(port):
            return None
        # vừa bật mà đã thoát thì cho bật lại ngay
        died = _proc is not None and _proc.poll() is not None
        if died or time.time() - _last_spawn >= RESPAWN_GAP:
            print("  Đang bật muse2api (chạy ẩn)...")
            err = _spawn(folder, port)
            if err:
                return err
            _last_spawn = time.time()
    if not wait:
        return None
    end = time.time() + wait
    while time.time() < end:
        if _alive(port):
            return None
        if _proc is not None and _proc.poll() is not None:
            return f"muse2api vừa bật đã tắt — xem lỗi trong {log_path()}"
        time.sleep(2)
    return f"muse2api chưa chạy sau {wait}s — xem lỗi trong {log_path()}"


def _error_text(resp):
    try:
        data = resp.json()
        msg = data.get("detail") or data.get("error") or data
        if isinstance(msg, dict):
            msg = msg.get("message") or msg
    except (ValueError, AttributeError):
        msg = resp.text
    return f"muse2api HTTP {resp.status_code} - {str(msg)[:300]}"


def accounts():
    """Tình trạng từng acc Muse (email đã che)."""
    _folder, port, key = _conn()
    try:
        r = _session.get(_base(port) + "/admin/accounts", headers=_headers(key), timeout=10)
        rows = r.json()["accounts"] if r.status_code == 200 else []
    except (requests.RequestException, ValueError, KeyError) as e:
        raise ValueError(f"muse2api không trả lời: {type(e).__name__}")
    return [{"label": re.sub(r"(?<=^..)[^@]*(?=@)", "***", a.get("label") or a["id"]),
             "enabled": a.get("enabled"), "ok": a.get("ok"), "note": (a.get("note") or "")[:200],
             "uses": a.get("use_count")} for a in rows]


# ---------------- Viết chữ ----------------

def chat(prompt, timeout=CHAT_TIMEOUT):
    """Gửi 1 prompt, trả về (text | None, error, usage). muse2api không
    báo số token nên usage luôn là (None, None)."""
    err = ensure_running()
    if err:
        return None, err, None
    _folder, port, key = _conn()
    payload = {"model": "muse-spark", "timeout": timeout,
               "messages": [{"role": "user", "content": prompt}]}
    try:
        # +60s: muse2api có thể đổi acc rồi thử lại trước khi trả lời
        resp = _session.post(_base(port) + "/v1/chat/completions",
                             json=payload, headers=_headers(key),
                             timeout=timeout * 2 + 60)
    except requests.RequestException as e:
        return None, f"muse2api không phản hồi: {e}", None
    if resp.status_code != 200:
        return None, _error_text(resp), None
    try:
        text = resp.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None, "muse2api không trả về nội dung", None
    if not (text or "").strip():
        return None, "muse2api trả về nội dung rỗng", None
    return text.strip(), None, (None, None)


# ---------------- Đăng nhập hàng loạt acc Muse (accgiare) ----------------
# Dùng chung logic với lệnh /addmuse, /museretry của bot Telegram — chạy
# tools/accgiare_auto_login.py ở tiến trình riêng (có thể mất vài phút/acc),
# trạng thái + log cuối cùng để trang web tự poll (giống kiểu reels.py).
_am_lock = threading.Lock()
_am_state = {"running": False, "message": "", "error": "", "log": ""}


def addmuse_status():
    with _am_lock:
        return dict(_am_state)


def _am_set(**kw):
    with _am_lock:
        _am_state.update(kw)


def _run_accgiare_tool(args, message):
    """Trả về chuỗi lỗi nếu không bắt đầu được (đang bận / thiếu file), None
    nếu đã bắt đầu chạy nền."""
    folder = find_dir()
    if not folder:
        return "không thấy thư mục muse2api"
    sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    python = os.path.join(folder, "venv", *sub)
    script = os.path.join(folder, "tools", "accgiare_auto_login.py")
    if not os.path.isfile(python):
        return "chưa cài thư viện cho muse2api (venv) — mở lại tool bằng Chay_WebAppWindows.bat để tự cài"
    if not os.path.isfile(script):
        return "không thấy tools/accgiare_auto_login.py trong thư mục muse2api"
    with _am_lock:
        if _am_state["running"]:
            return "đang có 1 việc đăng nhập acc Muse chạy rồi — đợi xong hoặc xem log"
        _am_state.update(running=True, message=message, error="", log="")

    def run():
        # Đọc từng dòng để trang web thấy tiến độ ngay, không đợi xong cả loạt.
        lines = []
        try:
            proc = subprocess.Popen([python, script, *args], cwd=folder,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True,
                                    encoding="utf-8", errors="replace",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            timer = threading.Timer(3600, proc.kill)
            timer.start()
            try:
                for line in proc.stdout:
                    lines.append(line.rstrip())
                    _am_set(log="\n".join(lines[-60:]))
                proc.wait()
            finally:
                timed_out = not timer.is_alive()
                timer.cancel()
            _am_set(running=False, error="quá 1 tiếng chưa xong — có thể bị treo, kiểm tra tay lại"
                    if timed_out else "")
        except Exception as e:  # noqa: BLE001
            _am_set(running=False, error=str(e)[:500])

    threading.Thread(target=run, daemon=True, name="accgiare-muse").start()
    return None


def start_addmuse(content: str, hidden=False):
    """content: nội dung file .txt người dùng dán/tải lên từ trang web, mỗi
    dòng `email|link_hòm_thư` (định dạng accgiare)."""
    lines = [ln.strip() for ln in (content or "").splitlines() if ln.strip() and "|" in ln]
    if not lines:
        return "không có dòng nào đúng định dạng email|link_hòm_thư"
    up_dir = paths.data_path("web_uploads")
    os.makedirs(up_dir, exist_ok=True)
    path = os.path.join(up_dir, f"accgiare_{int(time.time())}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return _run_accgiare_tool([path, "--no-chat-test", *(["--hidden"] if hidden else [])], f"Đang đăng nhập {len(lines)} acc Muse từ file vừa tải lên…")


def start_relogin_failed(hidden=False):
    return _run_accgiare_tool(["--relogin-failed", *(["--hidden"] if hidden else [])], "Đang quét và đăng nhập lại các acc Muse đang lỗi…")
