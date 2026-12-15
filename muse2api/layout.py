"""Nơi để dữ liệu và file .env của muse2api.

Khi nằm trong tool đăng bài: mọi thứ ở <tool>/data/muse2api/ để chỉ cần
chép thư mục data/ là mang đi hết. Chạy riêng: data/ và .env cạnh code.

Chỉ dùng thư viện chuẩn: tool đăng bài cũng nạp file này (khác venv)."""
import errno
import os
import shutil
import socket
import sys


def _tool_dir(base):
    root = os.path.dirname(os.path.abspath(base))
    if os.path.isfile(os.path.join(root, "app", "webapp.py")):
        return os.path.join(root, "data", "muse2api")
    return ""


def _has_accounts(folder):
    return os.path.isfile(os.path.join(folder, "accounts.json"))


def data_dir(base):
    forced = os.environ.get("MUSE2API_DATA_DIR", "").strip()
    if forced:
        return forced
    old, new = os.path.join(base, "data"), _tool_dir(base)
    # Chưa chuyển được thì vẫn dùng chỗ cũ, không mở kho tài khoản trống.
    if not new or (_has_accounts(old) and not _has_accounts(new)):
        return old
    return new


def env_path(base):
    old, new = os.path.join(base, ".env"), _tool_dir(base)
    if not new:
        return old
    new = os.path.join(new, ".env")
    if os.path.isfile(old) and not os.path.isfile(new):
        return old
    return new


def profile_root(base):
    """Profile trình duyệt (có phiên đăng nhập). Trong tool thì cũng nằm trong
    data/. Linux giữ ở $HOME vì chromium bản snap chỉ ghi được ở đó."""
    home = _home_profiles()
    new = _tool_dir(base)
    if not new or sys.platform.startswith("linux"):
        return home
    new = os.path.join(new, "profiles")
    # Chưa chuyển được thì vẫn dùng chỗ cũ, lần mở tool sau chuyển tiếp.
    if os.path.isdir(home) and not os.path.exists(new):
        return home
    return new


def _home_profiles():
    return os.path.join(os.path.expanduser("~"), "muse2api-profiles")


def _forced_profiles(base):
    """Người dùng tự đặt chỗ để profile thì không chuyển."""
    if os.environ.get("MUSE2API_PROFILE_ROOT", "").strip():
        return True
    try:
        with open(env_path(base), encoding="utf-8-sig") as f:
            return any(k.strip() == "MUSE2API_PROFILE_ROOT" and v.strip()
                       for k, _, v in (line.partition("=") for line in f))
    except OSError:
        return False


def _move_profiles(old, new):
    """Trả về câu thông báo. Khác ổ đĩa thì chép sang và giữ nguyên bản cũ."""
    try:
        os.makedirs(os.path.dirname(new), exist_ok=True)
        if os.path.isdir(new) and not os.listdir(new):
            os.rmdir(new)
        try:
            os.rename(old, new)
            return "Đã chuyển profile trình duyệt muse2api vào data\\muse2api\\profiles."
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
        shutil.copytree(old, new + ".tmp", symlinks=True,
                        ignore=shutil.ignore_patterns("Singleton*"))
        os.rename(new + ".tmp", new)
        return (f"Đã chép profile trình duyệt muse2api vào data\\muse2api\\profiles. "
                f"Bản cũ ở {old} vẫn còn.")
    except (OSError, shutil.Error) as e:
        return (f"Chưa chuyển được profile trình duyệt muse2api ({str(e)[:200]}). "
                "Vẫn dùng chỗ cũ; tắt hết cửa sổ rồi mở lại.")


def _env_port(base):
    try:
        with open(env_path(base), encoding="utf-8-sig") as f:
            for line in f:
                k, _, v = line.partition("=")
                if k.strip() == "MUSE2API_PORT":
                    return int(v.strip().strip("'\""))
    except (OSError, ValueError):
        pass
    return 18620


def _listening(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _move_data(old, new):
    """Chuyển cả thư mục; lỗi giữa chừng thì trả lại hết."""
    os.makedirs(os.path.dirname(new), exist_ok=True)
    if os.path.isdir(new) and not os.listdir(new):
        os.rmdir(new)
    if not os.path.exists(new):
        os.rename(old, new)
        return
    names = os.listdir(old)
    clash = [n for n in names if os.path.exists(os.path.join(new, n))]
    if clash:
        raise OSError("hai nơi cùng có: " + ", ".join(sorted(clash)[:5]))
    done = []
    try:
        for n in names:
            os.rename(os.path.join(old, n), os.path.join(new, n))
            done.append(n)
    except OSError:
        for n in reversed(done):
            os.rename(os.path.join(new, n), os.path.join(old, n))
        raise
    os.rmdir(old)


def migrate(base):
    """Chuyển dữ liệu + .env từ trong muse2api/ và profile trình duyệt từ
    $HOME sang data/muse2api/. Trả về danh sách câu thông báo. Không xoá
    và không ghi đè gì."""
    new = _tool_dir(base)
    if not new or os.environ.get("MUSE2API_DATA_DIR", "").strip():
        return []
    old = os.path.join(base, "data")
    old_env = os.path.join(base, ".env")
    new_env = os.path.join(new, ".env")
    need_data = _has_accounts(old) and not _has_accounts(new)
    need_env = os.path.isfile(old_env) and not os.path.isfile(new_env)
    old_prof, new_prof = _home_profiles(), os.path.join(new, "profiles")
    need_prof = (not sys.platform.startswith("linux") and os.path.isdir(old_prof)
                 and not (os.path.isdir(new_prof) and os.listdir(new_prof))
                 and not _forced_profiles(base))
    notes = []
    if _has_accounts(old) and _has_accounts(new):
        notes.append("muse2api: có tài khoản ở cả muse2api\\data và "
                     "data\\muse2api. Tool dùng data\\muse2api, bản cũ để "
                     "nguyên.")
    if not (need_data or need_env or need_prof):
        return notes
    if _listening(_env_port(base)):
        return notes + ["muse2api đang chạy nên chưa chuyển dữ liệu, lần mở "
                        "tool sau sẽ chuyển."]
    if need_data:
        try:
            _move_data(old, new)
            notes.append("Đã chuyển dữ liệu muse2api sang data\\muse2api.")
        except OSError as e:
            # data chưa đi thì .env cũng ở lại cho khỏi nửa nọ nửa kia
            return notes + [f"Chưa chuyển được dữ liệu muse2api ({e}). Tool "
                            "vẫn dùng chỗ cũ; tắt hết cửa sổ rồi mở lại."]
    if need_env:
        try:
            os.makedirs(new, exist_ok=True)
            os.rename(old_env, new_env)
            notes.append("Đã chuyển muse2api\\.env sang data\\muse2api.")
        except OSError as e:
            notes.append(f"Chưa chuyển được muse2api\\.env ({e}).")
    if need_prof:
        notes.append(_move_profiles(old_prof, new_prof))
    return notes
