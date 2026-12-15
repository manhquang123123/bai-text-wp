"""Tự cập nhật từ GitHub.

Tải bản mới của nhánh chính (zip), so từng file với bản đang chạy rồi chép đè
phần khác biệt. KHÔNG bao giờ đụng vào data/ (Page, token, acc Muse...), venv,
hay file .env. Bản cũ được lưu ở data/backups/ trước khi ghi đè.

Cập nhật xong tool thoát với mã 3; Chay_WebAppWindows.bat thấy mã này thì tự
cài thư viện còn thiếu rồi mở lại."""

import io
import json
import os
import re
import shutil
import threading
import time
import zipfile

import requests

import paths
import webapp_db as db

ROOT = paths.BASE_DIR
VERSION_FILE = os.path.join(ROOT, "version.json")
STATE_PATH = paths.data_path("update_state.json")
BRANCH = "main"
RESTART_CODE = 3
MAX_ZIP_BYTES = 40 * 1024 * 1024
CHECK_EVERY = 6 * 3600

# Chỉ chép những chỗ này. Bản thân file .bat không chép đè lúc đang chạy:
# cmd đọc file .bat theo từng dòng, ghi đè giữa chừng làm nó chạy sai.
ALLOWED_TOP = {"app", "muse2api"}
ALLOWED_ROOT_FILES = {"version.json", "README.md", ".gitignore", ".gitattributes"}
SKIP_PARTS = {"data", "venv", "__pycache__", ".git", ".github", "node_modules"}
SKIP_NAMES = re.compile(r"^(\.env|\.env\..*|.*\.pyc|.*\.log|.*\.db|accounts\.json)$")

_lock = threading.Lock()
_state = {"checking": False, "applying": False, "error": "", "available": None,
          "changed": [], "checked_at": 0}


def local_info():
    try:
        with open(VERSION_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def repo():
    slug = str(local_info().get("repo") or "").strip()
    return slug if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", slug) and not slug.startswith("OWNER/") else ""


def _saved():
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def status():
    with _lock:
        out = dict(_state)
    info, saved = local_info(), _saved()
    return {**out, "version": info.get("version") or "?", "repo": repo(),
            "updated_at": saved.get("updated_at") or 0, "notes": saved.get("notes") or ""}


def _wanted(rel):
    """Đường dẫn tương đối (dấu /) có được phép chép không."""
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts) or any(p in SKIP_PARTS for p in parts[:-1]):
        return False
    if SKIP_NAMES.match(parts[-1]):
        return False
    if len(parts) == 1:
        return parts[0] in ALLOWED_ROOT_FILES
    return parts[0] in ALLOWED_TOP


def _norm(rel, data):
    """Bỏ khác biệt xuống dòng Windows/Linux khi so sánh file chữ (file không có byte 0)."""
    return data if b"\0" in data[:8000] else data.replace(b"\r\n", b"\n")


HEADERS = {"User-Agent": "bai-text-wp-updater"}


def _zip_from_url(url):
    r = requests.get(url, timeout=60, stream=True, headers=HEADERS)
    if r.status_code != 200:
        raise ValueError(f"{r.status_code}")
    buf = io.BytesIO()
    for chunk in r.iter_content(65536):
        buf.write(chunk)
        if buf.tell() > MAX_ZIP_BYTES:
            raise ValueError("bản tải về quá lớn, bỏ qua")
    return zipfile.ZipFile(buf)


def _zip_from_jsdelivr(slug):
    """Luồng phụ 2: CDN jsDelivr (không dính giới hạn của github.com). Tải riêng từng file
    được phép rồi gói lại thành zip giống bản của GitHub."""
    r = requests.get(f"https://data.jsdelivr.com/v1/packages/gh/{slug}@{BRANCH}?structure=flat",
                     timeout=30, headers=HEADERS)
    if r.status_code != 200:
        raise ValueError(f"{r.status_code}")
    names = [f["name"].lstrip("/") for f in r.json().get("files", []) if _wanted(f["name"].lstrip("/"))]
    if not names:
        raise ValueError("không có file")
    total = 0
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            fr = requests.get(f"https://cdn.jsdelivr.net/gh/{slug}@{BRANCH}/{name}", timeout=30, headers=HEADERS)
            if fr.status_code != 200:
                raise ValueError(f"{fr.status_code} {name}")
            total += len(fr.content)
            if total > MAX_ZIP_BYTES:
                raise ValueError("bản tải về quá lớn, bỏ qua")
            z.writestr(f"{slug.split('/')[-1]}-{BRANCH}/{name}", fr.content)
    buf.seek(0)
    return zipfile.ZipFile(buf)


def _download(slug):
    """Thử lần lượt 3 nguồn; nguồn trước bị giới hạn/lỗi thì chuyển sang nguồn sau."""
    sources = (
        ("GitHub codeload", lambda: _zip_from_url(f"https://codeload.github.com/{slug}/zip/refs/heads/{BRANCH}")),
        ("GitHub archive", lambda: _zip_from_url(f"https://github.com/{slug}/archive/refs/heads/{BRANCH}.zip")),
        ("jsDelivr", lambda: _zip_from_jsdelivr(slug)),
    )
    errors = []
    for name, fetch in sources:
        try:
            return fetch()
        except (ValueError, requests.RequestException, zipfile.BadZipFile) as e:
            errors.append(f"{name}: {e}")
    if all(x.endswith(": 404") for x in errors):
        raise ValueError("không thấy repo hoặc nhánh main trên GitHub (repo phải để công khai)")
    raise ValueError("không tải được từ cả 3 nguồn — " + "; ".join(errors))


def _remote_files(z):
    """{đường dẫn: nội dung} của các file được phép, bỏ thư mục gốc do GitHub thêm."""
    files = {}
    for info in z.infolist():
        if info.is_dir() or "/" not in info.filename:
            continue
        rel = info.filename.split("/", 1)[1]
        if _wanted(rel):
            files[rel] = z.read(info)
    return files


def _diff(files):
    changed = []
    for rel, data in files.items():
        path = os.path.join(ROOT, *rel.split("/"))
        try:
            with open(path, "rb") as f:
                same = _norm(rel, f.read()) == _norm(rel, data)
        except OSError:
            same = False
        if not same and os.path.basename(rel) != "Chay_WebAppWindows.bat":
            changed.append(rel)
    return sorted(changed)


def _verify(files):
    """Bản tải về phải trông đúng là tool này và mã Python phải biên dịch được."""
    if "app/webapp.py" not in files or "version.json" not in files:
        raise ValueError("bản tải về không phải tool này")
    for rel, data in files.items():
        if rel.endswith(".py"):
            try:
                compile(data, rel, "exec")
            except SyntaxError as e:
                raise ValueError(f"file {rel} trên GitHub bị lỗi cú pháp (dòng {e.lineno}), không cập nhật")


def check(force=False):
    """Kiểm tra có bản mới không. Trả về status()."""
    slug = repo()
    with _lock:
        if _state["checking"] or _state["applying"]:
            return status()
        if not force and time.time() - _state["checked_at"] < CHECK_EVERY:
            return status()
        _state.update(checking=True, error="")
    try:
        if not slug:
            raise ValueError("chưa đặt repo GitHub trong version.json")
        files = _remote_files(_download(slug))
        _verify(files)
        changed = _diff(files) if _is_newer(files) else []
        notes = ""
        try:
            notes = "; ".join(json.loads(files["version.json"]).get("highlights") or [])[:600]
        except ValueError:
            pass
        with _lock:
            _state.update(available=bool(changed), changed=changed, checked_at=time.time(),
                          remote_version=json.loads(files["version.json"]).get("version"), remote_notes=notes)
    except (ValueError, requests.RequestException, zipfile.BadZipFile) as e:
        with _lock:
            _state.update(error=str(e)[:300] if isinstance(e, ValueError) else f"không tải được từ GitHub: {type(e).__name__}",
                          checked_at=time.time())
    finally:
        with _lock:
            _state["checking"] = False
    return status()


def _ver(text):
    return tuple(int(x) for x in re.findall(r"\d+", str(text or ""))[:4])


def _is_newer(files):
    """Chỉ coi là có bản mới khi số bản trên GitHub lớn hơn bản đang chạy."""
    try:
        remote = json.loads(files["version.json"]).get("version")
        with open(VERSION_FILE, encoding="utf-8") as fh:
            local = json.load(fh).get("version")
    except (ValueError, KeyError, OSError):
        return True
    return _ver(remote) > _ver(local)


def apply():
    """Tải, sao lưu, chép đè. Trả về danh sách file đã đổi. ValueError nếu không làm được."""
    slug = repo()
    if not slug:
        raise ValueError("chưa đặt repo GitHub trong version.json")
    with _lock:
        if _state["applying"] or _state["checking"]:
            raise ValueError("đang bận kiểm tra hoặc cập nhật")
        _state["applying"] = True
    try:
        files = _remote_files(_download(slug))
        _verify(files)
        if not _is_newer(files):
            return []          # GitHub không mới hơn: không ghi đè bản đang chạy
        changed = _diff(files)
        if not changed:
            return []
        backup = os.path.join(paths.BACKUP_DIR, "update-" + time.strftime("%Y%m%d-%H%M%S"))
        for rel in changed:
            path = os.path.join(ROOT, *rel.split("/"))
            if os.path.exists(path):
                os.makedirs(os.path.dirname(os.path.join(backup, *rel.split("/"))), exist_ok=True)
                shutil.copy2(path, os.path.join(backup, *rel.split("/")))
        for rel in changed:
            path = os.path.join(ROOT, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "wb") as f:
                f.write(files[rel])
            os.replace(path + ".new", path)
        try:
            notes = "; ".join(json.loads(files["version.json"]).get("highlights") or [])[:600]
        except ValueError:
            notes = ""
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"updated_at": int(time.time()), "files": len(changed), "notes": notes}, f)
        db.add_log("info", f"Đã cập nhật {len(changed)} file từ GitHub (bản cũ lưu ở {backup}).")
        with _lock:
            _state.update(available=False, changed=[])
        return changed
    finally:
        with _lock:
            _state["applying"] = False


def restart_soon(busy=lambda: False):
    """Thoát với mã 3 để file .bat mở lại; đợi phần đăng bài làm nốt việc đang dở."""
    def run():
        time.sleep(1.5)
        for _ in range(30):
            if not busy():
                break
            time.sleep(1)
        os._exit(RESTART_CODE)

    threading.Thread(target=run, daemon=True, name="restart").start()


def auto_check_loop(stop_event):
    """Ngầm hỏi GitHub mỗi vài giờ để hiện chấm báo có bản mới; không tự cài."""
    stop_event.wait(30)
    while not stop_event.is_set():
        try:
            check(force=True)
        except Exception:  # noqa: BLE001 - luồng nền không được chết
            pass
        stop_event.wait(CHECK_EVERY)
