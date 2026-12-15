"""Ảnh đại diện WordPress, mỗi site (domain) một ảnh, mọi Page trên site đó dùng chung.

File nằm trong data/wp_image/ (không bị cập nhật tool ghi đè). Lên site nào thì
tải ảnh lên thư viện site đó một lần và nhớ mã ảnh, các bài sau dùng lại.
site_id 0 là site mặc định ở tab Cài đặt."""

import base64
import hashlib
import os

import paths
import webapp_db as db
import wp_api

DIR = paths.data_path("wp_image")
MAX_BYTES = 700_000
TYPES = (("png", "image/png"), ("jpg", "image/jpeg"), ("gif", "image/gif"), ("webp", "image/webp"))


def _kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return TYPES[0]
    if data.startswith(b"\xff\xd8\xff"):
        return TYPES[1]
    if data.startswith(b"GIF8"):
        return TYPES[2]
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return TYPES[3]
    raise ValueError("chỉ nhận ảnh png, jpg, gif, webp")


def _file(site_id):
    if os.path.isdir(DIR):
        for name in os.listdir(DIR):
            if name.rsplit(".", 1)[0] == f"site-{int(site_id)}":
                return os.path.join(DIR, name)
    return None


def current(site_id):
    """{data, mime, name, hash} của ảnh site này, hoặc None."""
    path = _file(site_id)
    if not path:
        return None
    with open(path, "rb") as f:
        data = f.read()
    try:
        ext, mime = _kind(data)
    except ValueError:
        return None
    return {"data": data, "mime": mime, "name": f"anh-dai-dien.{ext}",
            "hash": hashlib.sha1(data).hexdigest()}


def enabled(site_id):
    row = db._one("SELECT enabled FROM wp_images WHERE site_id = ?", (int(site_id),))
    return bool(row["enabled"]) if row else True


def set_enabled(site_id, on):
    db.run("INSERT INTO wp_images (site_id, enabled) VALUES (?,?)"
           " ON CONFLICT(site_id) DO UPDATE SET enabled = excluded.enabled", (int(site_id), int(bool(on))))


def save(site_id, data_url):
    try:
        data = base64.b64decode(str(data_url).split(",", 1)[-1], validate=True)
    except ValueError:
        raise ValueError("ảnh không đọc được")
    if not 100 <= len(data) <= MAX_BYTES:
        raise ValueError("ảnh quá lớn (tối đa 700KB sau khi thu nhỏ)")
    ext, _mime = _kind(data)
    delete(site_id)
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, f"site-{int(site_id)}.{ext}"), "wb") as f:
        f.write(data)


def delete(site_id):
    path = _file(site_id)
    if path:
        os.remove(path)


def listing():
    sites = [{"site_id": 0, "label": db.wp_config()["url"] or "Site mặc định"}] + [
        {"site_id": s["id"], "label": s["url"]} for s in db.list_wp_sites()]
    out = []
    for s in sites:
        img = current(s["site_id"])
        out.append({**s, "exists": bool(img), "enabled": enabled(s["site_id"]),
                    "preview": f"data:{img['mime']};base64," + base64.b64encode(img["data"]).decode() if img else ""})
    return out


# ---------------- Gắn vào bài ----------------

def _media_id(site, img, fresh=False):
    """Mã ảnh trên site: dùng lại nếu đã tải lên, không thì tải lên. None nếu không được."""
    url = str(site["url"]).rstrip("/")
    if not fresh:
        row = db._one("SELECT media_id FROM wp_media WHERE site_url = ? AND hash = ?", (url, img["hash"]))
        if row:
            return row["media_id"]
    media_id, err = wp_api.upload_media(site, img["data"], img["name"], img["mime"])
    if err:
        db.add_log("warn", f"Không tải được ảnh đại diện lên {url}: {err}. Bài vẫn đăng, không có ảnh.")
        return None
    db.run("INSERT OR REPLACE INTO wp_media (site_url, hash, media_id) VALUES (?,?,?)", (url, img["hash"], media_id))
    return media_id


def create_post(site, title, content):
    """Đăng bài, gắn ảnh đại diện của site nếu có và đang bật. Trả về (id, link, lỗi)."""
    img = current(site["id"]) if enabled(site["id"]) else None
    media = _media_id(site, img) if img else None
    post = wp_api.create_post(site, title, content, media)
    if media and post[2] and "featured_media" in post[2]:      # ảnh đã bị xoá khỏi thư viện site
        media = _media_id(site, img, fresh=True)
        post = wp_api.create_post(site, title, content, media)
    return post
