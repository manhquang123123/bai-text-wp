"""Đăng bài lên WordPress qua REST API, xác thực bằng Application Password
(WordPress tạo ở Users -> Profile -> Application Passwords, KHÔNG phải mật
khẩu đăng nhập thường).

`site` là dict của webapp_db.wp_config(): url, user, app_password, proxy,
protocol, status, category."""

import re
import time

import requests

import fb_api

TIMEOUT = 60
RETRIES = 3
RETRY_DELAY = 5
# Server/Cloudflare từ chối trước khi xử lý, nên gửi lại không tạo bài trùng.
# 500/504/524 và lỗi mạng thì bài có thể đã tạo rồi: không tự gửi lại.
RETRY_STATUS = (429, 502, 503, 520, 521, 522, 523)
HEADERS = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                          " (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")}


def _request(site, method, path, **kwargs):
    """Trả về (dữ liệu JSON | None, lỗi | None)."""
    url = str(site.get("url") or "").strip().rstrip("/")
    if not url:
        return None, "chưa nhập link site WordPress"
    if not re.match(r"^https?://", url):
        return None, "link site phải bắt đầu bằng http:// hoặc https://"
    try:
        for attempt in range(RETRIES + 1):
            r = requests.request(
                method, f"{url}/wp-json/wp/v2/{path}", headers={**HEADERS, **kwargs.pop("headers", {})},
                auth=(site.get("user") or "", site.get("app_password") or ""),
                proxies=fb_api.build_proxies(site.get("proxy"), site.get("protocol")),
                timeout=TIMEOUT, **kwargs)
            if r.status_code not in RETRY_STATUS or attempt == RETRIES:
                break
            time.sleep(RETRY_DELAY)
    except requests.RequestException as e:
        return None, f"không kết nối được tới site: {type(e).__name__}"
    if r.status_code == 403 and "cloudflare" in r.text.lower():
        return None, "Cloudflare chặn (403) — thử điền proxy US cho site này"
    if r.status_code == 401:
        return None, "sai user hoặc Application Password"
    if r.status_code == 404 and "rest_post_invalid_id" in r.text:
        return None, "không thấy bài WordPress này"
    if r.status_code == 404:
        return None, "không thấy WordPress REST API ở link này (kiểm tra lại URL site)"
    try:
        data = r.json()
    except ValueError:
        return None, f"HTTP {r.status_code}: site trả về dữ liệu không phải JSON"
    if r.status_code not in (200, 201):
        why = data.get("message") if isinstance(data, dict) else ""
        return None, f"HTTP {r.status_code}: {str(why or r.text)[:300]}"
    return data, None


def test_connection(site):
    """Kiểm tra site, tài khoản và chuyên mục. Trả về (tên hiển thị | None, lỗi | None)."""
    data, err = _request(site, "GET", "users/me")
    if not err:
        _cat, err = _category_id(site)
    return (None, err) if err else (data.get("name") or site.get("user"), None)


def _category_id(site):
    slug = str(site.get("category") or "").strip()
    if not slug:
        return None, None
    data, err = _request(site, "GET", "categories", params={"slug": slug})
    if err:
        return None, err
    if not data:
        return None, f"site không có chuyên mục nào slug là '{slug}'"
    return data[0]["id"], None


def upload_media(site, data, filename, mime):
    """Tải 1 ảnh vào thư viện site. Trả về (media_id | None, lỗi | None)."""
    res, err = _request(site, "POST", "media", data=data, headers={
        "Content-Disposition": f'attachment; filename="{filename}"', "Content-Type": mime})
    return (None, err) if err else (res.get("id"), None)


def create_post(site, title, content, featured_media=None):
    """Tạo 1 bài viết WordPress. Trả về (post_id, post_url, lỗi)."""
    category, err = _category_id(site)
    if err:
        return None, None, err
    body = {"title": title, "content": content, "status": site.get("status") or "publish"}
    if category:
        body["categories"] = [category]
    if featured_media:
        body["featured_media"] = featured_media
    data, err = _request(site, "POST", "posts", json=body)
    if err:
        return None, None, err
    return data.get("id"), data.get("link"), None


# ---------------- Quản lý bài đã có ----------------

def _checked(result):
    data, err = result
    if err:
        raise ValueError(err)
    return data


def list_posts(site, search="", limit=20):
    params = {"per_page": limit, "status": "publish,future,draft,pending,private",
              "_fields": "id,title,link,status,date"}
    if search:
        params["search"] = search
    return [{"wp_post_id": p["id"], "title": (p.get("title") or {}).get("rendered"),
             "link": p.get("link"), "status": p.get("status"), "date": p.get("date")}
            for p in _checked(_request(site, "GET", "posts", params=params))]


def get_post(site, post_id):
    p = _checked(_request(site, "GET", f"posts/{int(post_id)}", params={"context": "edit"}))
    return {"wp_post_id": p["id"], "title": p["title"].get("raw"), "link": p.get("link"),
            "content": p["content"].get("raw"), "status": p.get("status")}


def update_post(site, post_id, fields):
    _checked(_request(site, "POST", f"posts/{int(post_id)}", json=fields))


def trash_post(site, post_id):
    """Bỏ vào thùng rác WordPress (khôi phục được trong trang quản trị)."""
    _checked(_request(site, "DELETE", f"posts/{int(post_id)}"))


def list_categories(site):
    return [{"slug": c["slug"], "name": c["name"], "posts": c["count"]} for c in _checked(
        _request(site, "GET", "categories", params={"per_page": 100, "_fields": "slug,name,count"}))]
