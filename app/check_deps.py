# -*- coding: utf-8 -*-
"""Kiểm tra + cài thư viện Python cho tool video mồi.

Chạy tự động từ Chay_WebAppWindows.bat (Windows) hoặc
Chay_WebAppMacOS.command (macOS) trước khi mở webapp.py: máy mới
chưa có gì thì tự cài hết, máy đã đủ thì qua ngay không chạm mạng.
Chỉ dùng thư viện chuẩn của Python nên luôn chạy được, kể cả khi
chưa có bất kỳ thư viện ngoài nào.

Cách dùng:
  py check_deps.py              kiểm tra, thiếu thì tự cài (Windows)
  python3 check_deps.py         kiểm tra, thiếu thì tự cài (macOS/Linux)
  py check_deps.py --check-only chỉ kiểm tra + báo thiếu, không cài

Thoát 0 = đủ thư viện (hoặc đã cài xong); khác 0 = còn thiếu.
"""

import hashlib
import importlib
import os
import subprocess
import sys

CHECK_DEPS_VERSION = 5
MIN_PYTHON = (3, 10)

# Lệnh pip để in ra khi hướng dẫn cài tay: Windows dùng launcher `py`,
# macOS/Linux dùng đúng Python đang chạy script này.
if sys.platform == "win32":
    PIP_CMD = "py -m pip"
else:
    PIP_CMD = '"' + sys.executable + '" -m pip'

# (tên import để kiểm tra, gói pip để cài)
CHECKS = [
    ("requests", "requests[socks]"),   # HTTP + proxy socks5/socks5h
    ("socks", "PySocks"),              # proxy socks5 (đi kèm requests[socks])
    ("curl_cffi", "curl_cffi"),        # gọi Graph API bằng token via
    ("playwright", "playwright"),      # cào bài của Page khác
    ("tzdata", "tzdata"),              # cơ sở dữ liệu múi giờ (Windows
                                       # không có sẵn, zoneinfo cần nó
                                       # để giờ Mỹ đúng quanh năm)
]


def fix_console_font():
    """Cửa sổ đen trên Windows dùng phông bitmap cũ ("Terminal") thì chữ có
    dấu hiện thành "?" hoặc mất dấu. Gặp phông đó thì đổi riêng cửa sổ này
    sang Consolas. Trả về True nếu đã đổi."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", wintypes.SHORT), ("Y", wintypes.SHORT)]

        class FONT(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.ULONG), ("nFont", wintypes.DWORD),
                        ("dwFontSize", COORD), ("FontFamily", wintypes.UINT),
                        ("FontWeight", wintypes.UINT),
                        ("FaceName", ctypes.c_wchar * 32)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetStdHandle.restype = wintypes.HANDLE
        for func in (k32.GetCurrentConsoleFontEx, k32.SetCurrentConsoleFontEx):
            func.argtypes = [wintypes.HANDLE, wintypes.BOOL,
                             ctypes.POINTER(FONT)]
        handle = k32.GetStdHandle(-11)
        font = FONT()
        font.cbSize = ctypes.sizeof(font)
        if not k32.GetCurrentConsoleFontEx(handle, False, ctypes.byref(font)):
            return False                    # không phải cửa sổ console
        if font.FontFamily & 0x4:           # đã là phông TrueType
            return False
        font.nFont = 0
        font.dwFontSize = COORD(0, 16)
        font.FontFamily = 54
        font.FontWeight = 400
        font.FaceName = "Consolas"
        return bool(k32.SetCurrentConsoleFontEx(handle, False,
                                                ctypes.byref(font)))
    except Exception:  # noqa: BLE001 - phông không đáng làm hỏng việc mở tool
        return False


def check_python_version(version_info):
    """True nếu Python đủ mới (3.10+)."""
    return version_info[:2] >= MIN_PYTHON


def tzdata_ok(zoneinfo_factory=None):
    """ZoneInfo có đọc được múi giờ Mỹ không. Đây mới là yêu cầu thật
    của tool (cảnh báo 'không tìm thấy múi giờ' xuất phát từ đây),
    còn `import tzdata` chỉ chứng tỏ gói có mặt, chưa chắc dùng được
    (gói hỏng/lệch vẫn import được)."""
    if zoneinfo_factory is None:
        from zoneinfo import ZoneInfo
        zoneinfo_factory = ZoneInfo
    try:
        zoneinfo_factory("America/New_York")
        return True
    except Exception:
        return False


def find_missing(checks=CHECKS, importer=None):
    """Tên import nào trong checks chưa import được (chưa cài).
    invalidate_caches để lần kiểm tra sau khi pip vừa cài xong nhìn
    thấy gói mới ngay trong cùng tiến trình."""
    importer = importer or importlib.import_module
    importlib.invalidate_caches()
    missing = []
    for name, _pkg in checks:
        try:
            importer(name)
        except ImportError:
            missing.append(name)
    return missing


def packages_for(missing):
    """Gói pip cần cài cho các import thiếu. requests[socks] đã gồm
    PySocks nên nếu requests thiếu thì không cài PySocks riêng."""
    wanted = [pkg for name, pkg in CHECKS if name in missing]
    if "requests[socks]" in wanted and "PySocks" in wanted:
        wanted.remove("PySocks")
    return wanted


def _run(cmd, runner=None):
    runner = runner or subprocess.run
    return runner(cmd, check=False)


def pip_available(runner=None):
    """pip có chạy được không (cùng Python đang chạy script này)."""
    r = _run([sys.executable, "-m", "pip", "--version"], runner)
    return r.returncode == 0


def ensure_pip(runner=None):
    """Đảm bảo có pip: dùng sẵn có, không thì tự tạo bằng ensurepip.
    Trả về True nếu pip dùng được."""
    if pip_available(runner):
        return True
    print("Chưa có pip, đang tự tạo bằng ensurepip...")
    r = _run([sys.executable, "-m", "ensurepip", "--upgrade"], runner)
    if r.returncode != 0:
        return False
    return pip_available(runner)


def install(packages, runner=None):
    """Cài các gói bằng pip của đúng Python đang chạy script này.
    Không dùng --quiet để người dùng thấy tiến trình (tránh cảm giác
    bị treo); --disable-pip-version-check để pip khỏi gọi mạng kiểm
    tra bản mới. Cài thường thất bại (hay gặp khi Python cài cho mọi
    user mà không chạy quyền admin) thì thử lại với --user, vẫn
    đúng Python đó và vẫn dùng được."""
    base = [sys.executable, "-m", "pip", "install",
            "--disable-pip-version-check"]
    print("Đang cài: " + " ".join(packages))
    r = _run(base + packages, runner)
    if r.returncode == 0:
        return True
    print("Cài thường thất bại (có thể do quyền ghi), thử lại với --user...")
    r = _run(base + ["--user"] + packages, runner)
    return r.returncode == 0


def ensure_deps(checks=CHECKS, importer=None, runner=None, check_only=False,
                tz_ok=None):
    """Kiểm tra toàn bộ, thiếu thì cài. Trả về mã thoát (0 = đủ)."""
    print(f"Kiểm tra thư viện (check_deps v{CHECK_DEPS_VERSION})...")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    if not check_python_version(sys.version_info):
        print(f"Python quá cũ ({sys.version.split()[0]}): tool cần Python "
              f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]} trở lên. Cài Python mới "
              "từ python.org rồi chạy lại.")
        return 1
    tz_ok = tz_ok or tzdata_ok
    missing = find_missing(checks, importer)
    if "tzdata" not in missing and not tz_ok():
        print("tzdata đã có nhưng zoneinfo vẫn không đọc được múi giờ "
              "Mỹ — sẽ cài lại tzdata.")
        missing.append("tzdata")
    if not missing:
        print("Đã đủ thư viện.")
        return 0
    print("Thiếu thư viện: " + ", ".join(missing))
    if check_only:
        print("Chạy không có --check-only để tự cài, hoặc cài tay:")
        print("  " + PIP_CMD + " install " + " ".join(packages_for(missing)))
        return 1
    if not ensure_pip(runner):
        print("Không tạo được pip. Cài lại Python (tích chọn pip) "
              "hoặc chạy: " + PIP_CMD + " -m ensurepip --upgrade")
        return 1
    if not install(packages_for(missing), runner):
        print("Cài thư viện thất bại (máy có mạng không? đủ quyền ghi "
              "không?). Cài tay:")
        print("  " + PIP_CMD + " install -r app/requirements.txt")
        return 1
    still = find_missing(checks, importer)
    if "tzdata" not in still and not tz_ok():
        still.append("tzdata")
    if still:
        print("Vẫn thiếu sau khi cài: " + ", ".join(still))
        print("Thử cài tay: " + PIP_CMD + " install -r app/requirements.txt")
        return 1
    print("Đã cài đủ thư viện.")
    return 0


# ---------------- muse2api (thư viện riêng trong muse2api/venv) ----------------

MUSE2API_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "muse2api")
# Tên import của các gói trong muse2api/requirements.txt
MUSE2API_IMPORTS = ("fastapi", "uvicorn", "pydantic", "requests", "websocket",
                    "multipart", "youtube_transcript_api", "socks", "yt_dlp")
MUSE2API_STAMP = "ht_requirements.sha1"   # nằm trong venv/


def _venv_python(venv):
    sub = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    return os.path.join(venv, *sub)


def _quiet(cmd, runner=None):
    """Chạy lệnh kiểm tra, không in gì. True nếu chạy được và thoát 0."""
    runner = runner or subprocess.run
    try:
        return runner(cmd, check=False, stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def ensure_muse2api(folder=MUSE2API_DIR, runner=None):
    """Tạo muse2api/venv và cài thư viện khi chưa có, thiếu, hỏng (chép từ
    máy khác) hoặc requirements.txt đổi sau khi cập nhật. Đã đủ thì qua
    ngay, không chạm mạng. Trả về True nếu muse2api dùng được (hoặc tool
    không kèm muse2api)."""
    requirements = os.path.join(folder, "requirements.txt")
    if not os.path.isfile(requirements):
        return True
    with open(requirements, "rb") as f:
        want = hashlib.sha1(f.read().replace(b"\r\n", b"\n")).hexdigest()
    venv = os.path.join(folder, "venv")
    python = _venv_python(venv)
    stamp = os.path.join(venv, MUSE2API_STAMP)
    try:
        with open(stamp, encoding="ascii") as f:
            have = f.read().strip()
    except (OSError, UnicodeError):
        have = ""
    works = os.path.isfile(python) and _quiet([python, "-c", "pass"], runner)
    probe = ("import importlib.util as u, sys; sys.exit(any("
             f"u.find_spec(m) is None for m in {MUSE2API_IMPORTS!r}))")
    # venv cài từ trước chưa có dấu: đủ thư viện thì chỉ ghi dấu
    ready = works and have in ("", want) and _quiet([python, "-c", probe],
                                                    runner)
    if not ready:
        have = ""
        print("Đang cài thư viện cho muse2api (lần đầu đợi vài phút)...")
        if not works:
            cmd = [sys.executable, "-m", "venv"]
            if os.path.isdir(venv):
                cmd.append("--clear")       # venv hỏng thì tạo lại
            if _run(cmd + [venv], runner).returncode != 0:
                return False
        if _run([python, "-m", "pip", "install", "--disable-pip-version-check",
                 "-r", requirements], runner).returncode != 0:
            return False
        print("Đã cài xong thư viện muse2api.")
    if have != want:
        try:
            with open(stamp, "w", encoding="ascii") as f:
                f.write(want)
        except OSError:
            pass
    return True


def ensure_chromium(runner=None):
    """Trình duyệt Chromium cho phần cào bài Page; đã có thì qua ngay."""
    probe = ("import os, sys; from playwright.sync_api import sync_playwright\n"
             "with sync_playwright() as p:\n"
             "    sys.exit(not os.path.exists(p.chromium.executable_path))")
    if _quiet([sys.executable, "-c", probe], runner):
        return True
    print("Đang tải trình duyệt Chromium để cào bài Page (đợi vài phút)...")
    return _run([sys.executable, "-m", "playwright", "install", "chromium"],
                runner).returncode == 0


def ensure_shortcuts(runner=None):
    """Windows: tạo/sửa lối tắt trên Desktop và Start Menu. PowerShell phải
    chạy trong console ẩn riêng: gọi thẳng trong cửa sổ tool (UTF-8) thì
    Windows đổi cửa sổ sang phông "Terminal", chữ tiếng Việt hỏng."""
    script = os.path.join(os.path.dirname(MUSE2API_DIR), "tools",
                          "tao_loi_tat.ps1")
    if os.name != "nt" or not os.path.isfile(script):
        return
    runner = runner or subprocess.run
    try:
        result = runner(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", script],
            check=False, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return                          # lối tắt không được chặn việc mở tool
    text = result.stdout.decode("mbcs", "replace").strip()
    if text:
        print(text)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    fix_console_font()
    check_only = "--check-only" in argv
    code = ensure_deps(check_only=check_only)
    if code == 0 and not check_only and not ensure_muse2api():
        # muse2api lỗi không chặn việc mở tool
        print("CHÚ Ý: chưa cài được thư viện muse2api (xem lỗi ở trên). Tool "
              "vẫn mở, riêng Muse2api chưa dùng được. Kiểm tra mạng rồi tắt, "
              "mở lại tool.")
    if code == 0 and not check_only and not ensure_chromium():
        print("CHÚ Ý: chưa tải được Chromium. Tool vẫn mở, riêng cào bài Page chưa "
              "dùng được. Kiểm tra mạng rồi mở lại tool.")
    if code == 0 and not check_only:
        ensure_shortcuts()
    return code


if __name__ == "__main__":
    sys.exit(main())
