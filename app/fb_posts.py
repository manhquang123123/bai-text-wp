"""Cào bài viết trên dòng thời gian của Page Facebook khác (không lấy
Reel/video): nội dung đầy đủ, link, giờ đăng, số cảm xúc/bình luận/chia sẻ.

Đọc thẳng dữ liệu Facebook gửi về, không đọc giao diện: vài bài đầu nằm ở
<script type="application/json"> của trang, các đợt sau ở gói /api/graphql/
khi cuộn, đều trong khối "timeline_list_feed_units". Cách đọc lấy từ tool
HT-Page-Reader. Lượt nào không ra bài thì dữ liệu thô được lưu ở data/debug/.

Dùng profile trình duyệt riêng data/profile-posts: người dùng tự đăng nhập
Facebook trong cửa sổ đó, tool không giữ mật khẩu. Mỗi lúc chỉ một việc
(đăng nhập hoặc cào) vì dùng chung profile."""

import json
import os
import random
import re
import shutil
import statistics
import threading
import time
from urllib.parse import parse_qs, unquote, urlparse

import paths
import webapp_db as db

PROFILE_DIR = paths.data_path("profile-posts")
VIA_ROOT = paths.data_path("vias-posts")
DEBUG_DIR = paths.data_path("debug")
MAX_PAGES = 10
MAX_POSTS = 2000           # giới hạn cào tay /scan 1 Page/lần
MAX_VIAS = 15
MAX_CONCURRENCY = 5         # số via cào cùng lúc tối đa 1 lượt
EMPTY_SCROLL_LIMIT = 8
FEED_WAIT_MS = 8000         # chờ gói dữ liệu mới tối đa sau mỗi lần cuộn
HEADLESS = False            # cấu trúc dữ liệu chỉ kiểm chứng trên cửa sổ hiện


# ---------------- Đọc dữ liệu Facebook ----------------

_MARK = "timeline_list_feed_units"
_SCRIPT_RE = re.compile(
    r'<script type="application/json"[^>]*>(.*?)</script>', re.DOTALL)
_UFI_PATH = ("comet_sections", "feedback", "story", "story_ufi_container",
             "story", "feedback_context", "feedback_target_with_context")


def _dig(obj, *path):
    for key in path:
        obj = obj.get(key) if isinstance(obj, dict) else None
    return obj


def _is_story(node):
    return (isinstance(node, dict) and node.get("__typename") == "Story"
            and bool(node.get("post_id"))
            and isinstance(_dig(node, "comet_sections", "content", "story"), dict))


def _find_stories(chunk):
    """(các bài trong timeline, còn trang sau? | None) của 1 gói JSON."""
    stories, has_next = [], None
    stack = [(chunk, False)]
    while stack:
        cur, inside = stack.pop()
        if isinstance(cur, list):
            stack.extend((v, inside) for v in reversed(cur))
            continue
        if not isinstance(cur, dict):
            continue
        # Gói trả chậm: {"label": "..timeline_list_feed_units..", "data": {...}}
        if _MARK in str(cur.get("label") or "") or _MARK in (cur.get("path") or []):
            node = _dig(cur, "data", "node")
            if _is_story(node):
                stories.append(node)
            info = _dig(cur, "data", "page_info", "has_next_page")
            has_next = info if info is not None else has_next
        if inside and _is_story(cur):
            stories.append(cur)
            continue        # không lấy bài được chia sẻ nằm bên trong
        children = []
        for key, val in cur.items():
            if key == _MARK and isinstance(val, dict):
                info = _dig(val, "page_info", "has_next_page")
                has_next = info if info is not None else has_next
                children.append((val.get("edges"), True))
            else:
                children.append((val, inside))
        stack.extend(reversed(children))
    return stories, has_next


def _count(ufi, key):
    feedback = _dig(ufi, "comet_ufi_summary_and_actions_renderer", "feedback") or {}
    for item in feedback.get("adaptive_ufi_action_renderers") or []:
        value = _dig(item, "feedback", key, "count")
        if isinstance(value, int):
            return value
    value = _dig(feedback, key, "count")
    return value if isinstance(value, int) else None


def _kind(content, url):
    """'video' | 'photo' | 'text', đoán theo phần đính kèm của bài."""
    attached = json.dumps(content.get("attachments") or [])
    if ("/reel/" in url or "/videos/" in url or "fb_shorts" in attached
            or '"__typename": "Video"' in attached):
        return "video"
    return "photo" if '"__typename": "Photo"' in attached else "text"


def _story_to_post(node):
    """None nếu bài không có chữ."""
    content = _dig(node, "comet_sections", "content", "story")
    text = (_dig(content, "message", "text")
            or _dig(content, "attached_story", "message", "text") or "").strip()
    if not text:
        return None
    url = node.get("permalink_url") or content.get("wwwURL") or ""
    actors = node.get("actors") or content.get("actors") or [{}]
    ufi = _dig(node, *_UFI_PATH)
    return {
        "post_id": str(node["post_id"]),
        "page_name": actors[0].get("name"),
        "caption": text,
        "url": url,
        "kind": _kind(content, url),
        "created_time": node.get("creation_time") or _dig(
            node, "comet_sections", "timestamp", "story", "creation_time"),
        "likes": _count(ufi, "reaction_count"),
        "comments": _dig(ufi, "comment_rendering_instance", "comments", "total_count"),
        "shares": _count(ufi, "share_count"),
    }


def posts_from_text(text):
    """Trang HTML hoặc gói graphql (nhiều dòng JSON) -> (các bài, còn nữa?)."""
    pieces = (_SCRIPT_RE.findall(text) if text.lstrip().startswith("<")
              else text.split("\n"))
    posts, has_next = [], None
    for piece in pieces:
        if _MARK not in piece:
            continue
        try:
            chunk = json.loads(piece)
        except ValueError:
            continue
        stories, more = _find_stories(chunk)
        has_next = more if more is not None else has_next
        posts += [p for p in map(_story_to_post, stories) if p]
    return posts, has_next


def page_slug(link):
    """Link Page / link bài viết của Page / tên rút gọn -> slug; None nếu sai."""
    text = str(link or "").strip()
    if re.fullmatch(r"[A-Za-z0-9.\-]{3,}", text) and "facebook.com" not in text:
        return text
    url = urlparse(text if "//" in text else "https://" + text)
    host = (url.hostname or "").lower()
    if host != "facebook.com" and not host.endswith(".facebook.com"):
        return None
    parts = [unquote(p) for p in url.path.split("/") if p]
    if not parts:
        return None
    if parts[0] == "profile.php":
        pid = parse_qs(url.query).get("id", [""])[0]
        return f"profile.php?id={pid}" if pid.isdigit() else None
    if parts[0] in ("pages", "people") and len(parts) >= 3:
        return f"profile.php?id={parts[2]}" if parts[2].isdigit() else None
    if parts[0] in ("reel", "watch", "groups", "share", "story.php"):
        return None         # link 1 bài/1 video, không phải link Page
    return parts[0]


def page_url_for(slug):
    if slug.startswith("profile.php"):
        return f"https://www.facebook.com/{slug}"
    return f"https://www.facebook.com/{slug}"


def dump_debug(slug, texts):
    """Lưu dữ liệu thô của 1 lượt cào không ra bài nào, để soát lại dấu
    hiệu nhận diện bài viết trong _find_stories()/_story_to_post()."""
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        path = os.path.join(DEBUG_DIR, f"posts_{slug.replace('/', '_').replace('?', '_')}"
                                       f"_{int(time.time())}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n\n=====PIECE=====\n\n".join(texts[:50]))
        return path
    except OSError:
        return None


# ---------------- Dữ liệu ----------------

def init():
    db.run("""CREATE TABLE IF NOT EXISTS posts (
        post_id TEXT PRIMARY KEY,
        page_slug TEXT NOT NULL,
        page_name TEXT,
        caption TEXT NOT NULL DEFAULT '',
        created_time INTEGER,
        updated_at INTEGER NOT NULL)""")
    cols = {r["name"] for r in db.run("PRAGMA table_info(posts)", fetch=True)}
    for name, kind in (("url", "TEXT NOT NULL DEFAULT ''"), ("kind", "TEXT NOT NULL DEFAULT ''"),
                       ("likes", "INTEGER"), ("comments", "INTEGER"), ("shares", "INTEGER")):
        if name not in cols:
            db.run(f"ALTER TABLE posts ADD COLUMN {name} {kind}")
    db.run("""CREATE TABLE IF NOT EXISTS scrape_vias (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        proxy TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'chưa đăng nhập',
        created_at INTEGER NOT NULL)""")
    if "enabled" not in {r["name"] for r in db.run("PRAGMA table_info(scrape_vias)", fetch=True)}:
        db.run("ALTER TABLE scrape_vias ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
    db.run("CREATE TABLE IF NOT EXISTS scrape_keepalive ("
           " key TEXT PRIMARY KEY, last INTEGER NOT NULL, result TEXT NOT NULL)")


# ---------------- Kho via (nhiều nick, cào song song) ----------------

def list_vias():
    keep = keepalive_state()
    return [{**v, "keepalive": keep.get(str(v["id"]))}
            for v in db.run("SELECT * FROM scrape_vias ORDER BY id", fetch=True)]


def get_via(via_id):
    rows = db.run("SELECT * FROM scrape_vias WHERE id = ?", (via_id,), fetch=True)
    return rows[0] if rows else None


def add_via(name, proxy):
    count = db.run("SELECT COUNT(*) AS n FROM scrape_vias", fetch=True)[0]["n"]
    if count >= MAX_VIAS:
        raise ValueError(f"tối đa {MAX_VIAS} via")
    name = (name or "").strip() or f"via {count + 1}"
    return db.run("INSERT INTO scrape_vias (name, proxy, created_at) VALUES (?,?,?)",
                  (name, proxy, int(time.time())))


def update_via(via_id, name, proxy, enabled=None):
    db.run("UPDATE scrape_vias SET name = ?, proxy = ? WHERE id = ?",
           (name, proxy, via_id))
    if enabled is not None:
        db.run("UPDATE scrape_vias SET enabled = ? WHERE id = ?", (int(bool(enabled)), via_id))


def set_via_status(via_id, text):
    db.run("UPDATE scrape_vias SET status = ? WHERE id = ?", (text, via_id))


def delete_via(via_id):
    db.run("DELETE FROM scrape_vias WHERE id = ?", (via_id,))
    db.run("DELETE FROM scrape_keepalive WHERE key = ?", (str(via_id),))
    shutil.rmtree(via_profile_dir(via_id), ignore_errors=True)


def via_profile_dir(via_id):
    return os.path.join(VIA_ROOT, str(via_id))


def _save(post, slug):
    """Lưu hoặc cập nhật bài. Page đăng lại bài cũ (trùng chữ) thì bỏ qua."""
    if db.run("SELECT 1 FROM posts WHERE caption = ? AND page_slug = ? AND post_id <> ?",
              (post["caption"], slug, post["post_id"]), fetch=True):
        return
    row = {**post, "page_slug": slug, "updated_at": int(time.time())}
    cols = [k for k in row if k != "post_id"]
    db.run(f"INSERT INTO posts (post_id, {', '.join(cols)})"
           f" VALUES (?{', ?' * len(cols)}) ON CONFLICT(post_id) DO UPDATE SET "
           + ", ".join(f"{k} = COALESCE(excluded.{k}, {k})" for k in cols),
           (row["post_id"], *(row[k] for k in cols)))


def list_posts():
    """Mọi bài đã cào, mới nhất trên đầu.
    used = đã lấy làm bài; engagement = cảm xúc + 2×bình luận + 3×chia sẻ;
    score = engagement so với mức giữa (trung vị) của chính Page nguồn."""
    rows = db.run("SELECT * FROM posts ORDER BY COALESCE(created_time, updated_at) DESC",
                  fetch=True)
    used, by_page = db.used_post_ids(), {}
    for r in rows:
        r["url"] = r["url"] or f"https://www.facebook.com/{r['post_id']}"
        r["used"] = r["post_id"] in used
        r["engagement"] = (None if r["likes"] is None else
                           r["likes"] + 2 * (r["comments"] or 0) + 3 * (r["shares"] or 0))
        if r["engagement"] is not None:
            by_page.setdefault(r["page_slug"], []).append(r["engagement"])
    for r in rows:
        mid = statistics.median(by_page.get(r["page_slug"]) or [0])
        r["score"] = (round(r["engagement"] / mid, 1)
                      if mid and r["engagement"] is not None else None)
    return rows


def clear(slug=None):
    if slug:
        db.run("DELETE FROM posts WHERE page_slug = ?", (slug,))
    else:
        db.run("DELETE FROM posts")


# ---------------- Trình duyệt ----------------

def playwright_proxy(raw):
    """'host:port[:user:pass]' hoặc 'scheme://user:pass@host:port' -> dict
    cho Playwright; để trống -> None. Sai dạng -> ValueError."""
    text = str(raw or "").strip()
    if not text:
        return None
    if "://" not in text:
        parts = text.split(":")
        if len(parts) not in (2, 4) or not parts[1].isdigit():
            raise ValueError("proxy phải là host:port hoặc host:port:user:pass")
        out = {"server": f"http://{parts[0]}:{parts[1]}"}
        if len(parts) == 4:
            out["username"], out["password"] = parts[2], parts[3]
        return out
    url = urlparse(text)
    if not url.hostname or not url.port:
        raise ValueError("proxy thiếu host hoặc port")
    out = {"server": f"{url.scheme}://{url.hostname}:{url.port}"}
    if url.username:
        out["username"] = unquote(url.username)
        out["password"] = unquote(url.password or "")
    return out


def parse_cookie_string(text):
    """Cookie dán từ DevTools ('tên=giá trị; tên=giá trị...') hoặc JSON (mảng
    cookie trình duyệt xuất ra) -> list cookie cho Playwright. Báo lỗi nếu
    thiếu c_user/xs (chưa chắc là cookie đăng nhập Facebook)."""
    text = (text or "").strip()
    if not text:
        raise ValueError("chưa dán cookie")
    if len(text) > 8000:
        raise ValueError("chuỗi cookie quá dài")
    cookies = []
    if text[:1] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            raise ValueError("cookie dạng JSON không đọc được")
        items = data.get("cookies", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("cookie dạng JSON không đúng dạng")
        for item in items:
            if isinstance(item, dict) and item.get("name") and "value" in item:
                cookies.append({"name": str(item["name"]), "value": str(item["value"]),
                                "domain": ".facebook.com", "path": "/"})
    else:
        for part in text.replace("\n", ";").split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name.strip():
                cookies.append({"name": name.strip(), "value": value.strip(),
                                "domain": ".facebook.com", "path": "/"})
    if not {"c_user", "xs"} <= {c["name"] for c in cookies}:
        raise ValueError("thiếu cookie c_user hoặc xs — chưa chắc là cookie "
                         "đăng nhập Facebook")
    return cookies


def _open(p, proxy, profile_dir=PROFILE_DIR, headless=None, hidden=False):
    """hidden: cửa sổ thật nhưng nằm ngoài màn hình, nên Facebook trả dữ liệu
    y như lúc hiện. Lúc hiện vẫn phải đặt vị trí, vì profile nhớ chỗ cũ."""
    os.makedirs(profile_dir, exist_ok=True)
    options = {"headless": HEADLESS if headless is None else headless,
               "locale": "en-US", "viewport": {"width": 1000, "height": 1400},
               # Cửa sổ bị che vẫn phải chạy, nếu không Facebook ngừng tải thêm.
               "args": [f"--window-position={'-32000,-32000' if hidden else '40,40'}",
                        "--disable-background-timer-throttling",
                        "--disable-backgrounding-occluded-windows",
                        "--disable-renderer-backgrounding"]}
    if proxy:
        options["proxy"] = proxy
    return p.chromium.launch_persistent_context(profile_dir, **options)


_LOGIN_WALL_JS = """() => [...document.querySelectorAll('input[type="password"]')]
  .some(i => i.offsetParent !== null
    && (i.closest('div[role="dialog"]') || document.body.innerText.includes('See more from')))"""
_UNAVAILABLE = ("This page isn't available", "This content isn't available right now",
                "Trang này không khả dụng")


class SessionDead(RuntimeError):
    """Nick cào bị văng: cào tiếp Page khác cũng vô ích."""


def _logged_in(ctx, page):
    url = page.url.lower()
    if "/login" in url or "checkpoint" in url:
        return False
    return any(c["name"] == "c_user"
               for c in ctx.cookies("https://www.facebook.com"))


def _login(p, proxy, profile_dir):
    """Mở cửa sổ cho người dùng tự đăng nhập, chờ tới khi họ đóng cửa sổ.
    Trả về (đã đăng nhập?, câu thông báo)."""
    ctx = _open(p, proxy, profile_dir)
    done = False
    try:
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.facebook.com/", timeout=60000,
                  wait_until="domcontentloaded")
        while ctx.pages and not _stop.is_set():
            done = _logged_in(ctx, ctx.pages[0])
            ctx.pages[0].wait_for_timeout(1000)
    except Exception:  # noqa: BLE001 - đóng cửa sổ giữa lúc đang hỏi
        pass
    finally:
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass
    return done, ("Đã đăng nhập Facebook, phiên được lưu." if done
                 else "Đã đóng cửa sổ, chưa thấy đăng nhập.")


def _import_cookie(p, proxy, cookies, profile_dir):
    """Nạp cookie dán tay vào profile — không hiện cửa sổ, kiểm tra ngay rồi
    đóng lại. Cookie cũ hết hạn sẽ không được ghi đè (giữ phiên đã có).
    Trả về (đã đăng nhập?, câu thông báo)."""
    ctx = _open(p, proxy, profile_dir, headless=True)
    try:
        ctx.add_cookies(cookies)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://www.facebook.com/", timeout=60000,
                  wait_until="domcontentloaded")
        page.wait_for_timeout(2000)
        ok = _logged_in(ctx, page)
    finally:
        ctx.close()
    return ok, ("Đã nhập cookie, phiên dùng được." if ok else
               "Đã nhập cookie nhưng Facebook không nhận — cookie có thể đã "
               "hết hạn hoặc sai định dạng.")


def _scrape_page(ctx, page, slug, max_posts, label="", trim=False):
    """Cuộn timeline, lưu bài có chữ. Trả về (số bài lấy được, số video bỏ qua)."""
    pending, seen, videos, raw = [], set(), set(), []
    has_next = None

    def on_response(response):
        if "/api/graphql" in response.url:
            pending.append(response)

    def take(texts):
        nonlocal has_next
        got = 0
        for text in texts:
            posts, more = posts_from_text(text)
            has_next = more if more is not None else has_next
            if not seen:
                raw.append(text)    # giữ lại để soát nếu cả lượt không ra bài
            for post in posts:
                pid = post["post_id"]
                if pid in seen or pid in videos:
                    continue
                got += 1
                if post["kind"] == "video":
                    videos.add(pid)
                elif len(seen) < max_posts:
                    seen.add(pid)
                    _save(post, slug)
        return got

    def drain():
        while pending:
            try:
                yield pending.pop(0).text()
            except Exception:  # noqa: BLE001 - gói đã bị trình duyệt bỏ
                continue

    page.on("response", on_response)
    try:
        page.goto(page_url_for(slug), timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not _logged_in(ctx, page) or page.evaluate(_LOGIN_WALL_JS):
            raise SessionDead("Facebook đang đòi đăng nhập hoặc checkpoint — "
                              "bấm Đăng nhập Facebook rồi cào lại.")
        html = page.content()
        take([html])
        take(drain())
        if not seen and not videos and any(m in html for m in _UNAVAILABLE):
            raise RuntimeError("Page không tồn tại hoặc không xem được")
        empty = 0
        while len(seen) < max_posts and empty < EMPTY_SCROLL_LIMIT and not _stop.is_set():
            _set(message=f"{label}{slug}: đã lấy {len(seen)} bài")
            if empty:       # kẹt: nhích lên rồi xuống lại để Facebook tải tiếp
                page.evaluate("window.scrollBy(0, -900)")
                page.wait_for_timeout(500)
            if trim:        # bỏ bài cũ khỏi DOM cho trang nhẹ, dữ liệu đã bắt qua mạng
                try:
                    page.evaluate(_TRIM_JS)
                except Exception:  # noqa: BLE001 - trang đang tải lại
                    pass
            page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            got = waited = 0
            while waited < FEED_WAIT_MS and not got and not _stop.is_set():
                page.wait_for_timeout(400)
                waited += 400
                got = take(drain())
            if has_next is False and not got:
                break
            empty = 0 if got else empty + 1
            page.wait_for_timeout(random.randint(800, 1800))
        if not seen and not videos:
            path = dump_debug(slug, raw)
            db.add_log("warn", f"Cào bài Page [{slug}]: không nhận ra bài nào"
                               f" — dữ liệu thô ở {path}.")
        return len(seen), len(videos)
    finally:
        page.remove_listener("response", on_response)


_TRIM_JS = """() => {
  const posts = [...document.querySelectorAll('div[role="article"]')]
    .filter(a => !a.parentElement.closest('div[role="article"]'));
  posts.slice(0, Math.max(0, posts.length - 6)).forEach(a => a.remove());
}"""


def _scan(p, proxy, slugs, max_posts, profile_dir=PROFILE_DIR, worker_label=""):
    s = db.get_all_settings()
    ctx = _open(p, proxy, profile_dir, hidden=s["scrape_headless"] == "1")
    results = []
    label = f"{worker_label} · " if worker_label else ""
    try:
        if s["scrape_block_media"] == "1":
            ctx.route("**/*", lambda route: route.abort()
                      if route.request.resource_type in ("image", "media", "font")
                      else route.continue_())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for slug in slugs:
            if _stop.is_set():
                break
            try:
                count, videos = _scrape_page(ctx, page, slug, max_posts, label,
                                             trim=s["scrape_trim_dom"] == "1")
                results.append(f"{slug}: {count} bài"
                               + (f" (bỏ qua {videos} video)" if videos else ""))
            except SessionDead:
                raise
            except Exception as e:  # noqa: BLE001 - 1 Page lỗi không hỏng Page khác
                first = str(e).strip().split("\n")[0][:200]
                results.append(f"{slug}: lỗi — {first}")
            db.add_log("info", f"Cào bài Page [{worker_label or 'profile chính'}] — {results[-1]}.")
    finally:
        ctx.close()
    return (f"{worker_label}: " if worker_label else "") + ("; ".join(results) or "đã dừng")


# ---------------- Chạy nền ----------------

_lock = threading.Lock()
_stop = threading.Event()
_state = {"running": False, "kind": "", "message": "", "error": ""}


def status():
    with _lock:
        return dict(_state)


def _set(**kw):
    with _lock:
        _state.update(kw)


def stop():
    _stop.set()


def _start(kind, message, work):
    with _lock:
        if _state["running"]:
            return "trình duyệt cào bài đang bận — đợi xong hoặc bấm Dừng"
        _state.update(running=True, kind=kind, message=message, error="")
    _stop.clear()

    def run():
        try:
            _set(message=work())
        except Exception as e:  # noqa: BLE001 - báo lên giao diện
            first = str(e).strip().split("\n")[0][:300]
            _set(error=first, message="")
            db.add_log("error", f"Cào bài Page: {first}")
        finally:
            _set(running=False)

    threading.Thread(target=run, daemon=True, name="fb-posts").start()
    return None


def start_login(proxy_text, via_id=None):
    proxy = playwright_proxy(proxy_text)
    profile_dir = via_profile_dir(via_id) if via_id else PROFILE_DIR

    def work():
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ok, msg = _login(p, proxy, profile_dir)
        if via_id:
            set_via_status(via_id, "sẵn sàng" if ok else "cần đăng nhập lại")
        _record(via_id or MAIN, OK if ok else DEAD)
        return msg

    return _start("login", "Đăng nhập trong cửa sổ vừa mở, xong thì đóng cửa sổ.", work)


def start_import_cookie(cookie_text, proxy_text, via_id=None):
    proxy = playwright_proxy(proxy_text)
    cookies = parse_cookie_string(cookie_text)     # kiểm tra trước khi mở trình duyệt
    profile_dir = via_profile_dir(via_id) if via_id else PROFILE_DIR

    def work():
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            ok, msg = _import_cookie(p, proxy, cookies, profile_dir)
        if via_id:
            set_via_status(via_id, "sẵn sàng" if ok else "cần đăng nhập lại")
        _record(via_id or MAIN, OK if ok else DEAD)
        return msg

    return _start("cookie", "Đang kiểm tra cookie…", work)


def pick_workers(n_pages=None):
    """Các luồng cào theo cài đặt: profile chính (nếu tick) + via sẵn sàng đang bật,
    tối đa 'số Page chạy cùng lúc'. Báo lỗi nếu không có luồng nào."""
    s = db.get_all_settings()
    try:
        limit = max(1, min(MAX_CONCURRENCY, int(s["scrape_concurrent"])))
    except ValueError:
        limit = 3
    ids = [0] if s["scrape_use_main"] == "1" else []
    ids += [v["id"] for v in list_vias() if v["enabled"] and v["status"] == "sẵn sàng"]
    if n_pages:
        limit = min(limit, n_pages)
    if not ids:
        raise ValueError("chưa có luồng nào: tick 'dùng profile chính' hoặc thêm/đăng nhập via")
    return ids[:limit]


def start_scan(slugs, max_posts, proxy_text, via_ids=None):
    """via_ids: id các luồng cùng cào (0 = profile chính); None = chọn theo cài đặt.
    Via có proxy riêng thì dùng, để trống = chạy thẳng; proxy_text chỉ cho profile chính."""
    default_proxy = playwright_proxy(proxy_text)
    via_ids = list(dict.fromkeys(via_ids)) if via_ids else pick_workers(len(slugs))
    if len(via_ids) > MAX_CONCURRENCY:
        raise ValueError(f"tối đa {MAX_CONCURRENCY} luồng cào cùng lúc")
    workers = []        # (tên, profile_dir, proxy)
    for vid in via_ids:
        if vid == 0:
            workers.append(("", PROFILE_DIR, default_proxy))
            continue
        via = get_via(vid)
        if via is None:
            raise ValueError(f"không thấy via #{vid}")
        workers.append((via["name"], via_profile_dir(vid),
                        playwright_proxy(via["proxy"])))      # via trống proxy = chạy thẳng
    if not workers:
        raise ValueError("chưa chọn luồng nào để cào")

    def work():
        from playwright.sync_api import sync_playwright
        assign = [[] for _ in workers]
        for i, slug in enumerate(slugs):
            assign[i % len(workers)].append(slug)
        results, failed = [""] * len(workers), [False] * len(workers)

        def run_one(i):
            if not assign[i] or _stop.is_set():
                return
            name, profile_dir, proxy = workers[i]
            try:
                with sync_playwright() as p:
                    results[i] = _scan(p, proxy, assign[i], max_posts, profile_dir, name)
            except Exception as e:  # noqa: BLE001 - 1 luồng lỗi không hỏng luồng khác
                first = str(e).strip().split("\n")[0][:200]
                results[i] = f"{name or 'profile chính'}: lỗi — {first}"
                failed[i] = True

        threads = [threading.Thread(target=run_one, args=(i,), daemon=True)
                   for i in range(len(workers))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        msg = "; ".join(r for r in results if r) or "đã dừng"
        if any(assign) and all(failed[i] for i in range(len(workers)) if assign[i]):
            raise RuntimeError(msg)
        return msg

    return _start("scan", "Đang mở trình duyệt…", work)


def logout_main():
    """Xoá dữ liệu đăng nhập của profile chính (phiên, cookie đã nạp)."""
    if status()["running"]:
        raise ValueError("đang cào — bấm Dừng trước")
    shutil.rmtree(PROFILE_DIR, ignore_errors=True)
    db.run("DELETE FROM scrape_keepalive WHERE key = ?", (MAIN,))


# ---------------- Tự gia hạn phiên ----------------
# Định kỳ mở profile đã đăng nhập, vào Facebook 1 lần để Facebook làm mới phiên
# (cookie dán tay cũng được gia hạn) và phát hiện sớm phiên đã văng.

MAIN = "main"
OK, DEAD, ERROR = "ok", "dead", "error"
RETRY_SECONDS = 3600          # lỗi mạng/profile bận: thử lại sau 1 giờ
CHECK_SECONDS = 600
FIRST_CHECK_SECONDS = 60
SETTLE_MS = 8000


def keepalive_state():
    return {r["key"]: {"last": r["last"], "result": r["result"]}
            for r in db.run("SELECT * FROM scrape_keepalive", fetch=True)}


def _record(key, result, now=None):
    db.run("INSERT OR REPLACE INTO scrape_keepalive (key, last, result) VALUES (?,?,?)",
           (str(key), int(time.time() if now is None else now), result))


def _overdue(entry, hours, now):
    """Số giây đã quá hạn (>= 0 là tới lượt), None nếu chưa tới hạn."""
    if not entry:
        return float(now)
    wait = RETRY_SECONDS if entry["result"] == ERROR else hours * 3600
    late = now - entry["last"] - wait
    return late if late >= 0 else None


def renew_session(profile_dir, proxy):
    """Mở profile (cửa sổ nằm ngoài màn hình), vào Facebook rồi đóng. OK/DEAD/ERROR.
    Không bấm gì, không đăng nhập hộ."""
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            ctx = _open(p, proxy, profile_dir, hidden=True)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto("https://www.facebook.com/", timeout=60000, wait_until="domcontentloaded")
                page.wait_for_timeout(SETTLE_MS)
                logged = _logged_in(ctx, page)
            finally:
                ctx.close()
    except Exception as e:  # noqa: BLE001 - mất mạng, proxy hỏng, profile đang bận
        db.add_log("warn", f"Gia hạn phiên Facebook chưa được: {str(e).splitlines()[0][:200]}")
        return ERROR
    return OK if logged else DEAD


def keepalive_tick(now=None):
    """Gia hạn tối đa 1 tài khoản tới hạn (lâu nhất trước). Không chạy khi đang cào.
    Trả về (khoá, kết quả) hoặc None."""
    try:
        hours = float(db.get_all_settings()["scrape_keepalive_hours"])
    except ValueError:
        hours = 24.0
    if hours <= 0 or status()["running"]:
        return None
    now = time.time() if now is None else now
    state = keepalive_state()
    default_proxy = db.get_all_settings()["scrape_proxy"]
    found = []          # (quá hạn, khoá, thư mục profile, proxy, via)
    if os.path.isdir(os.path.join(PROFILE_DIR, "Default")) and (state.get(MAIN) or {}).get("result") != DEAD:
        found.append((_overdue(state.get(MAIN), hours, now), MAIN, PROFILE_DIR, default_proxy, None))
    for via in list_vias():
        key = str(via["id"])
        if via["status"] == "sẵn sàng" and os.path.isdir(via_profile_dir(via["id"])):
            found.append((_overdue(state.get(key), hours, now), key, via_profile_dir(via["id"]),
                          via["proxy"], via))
    due = [f for f in found if f[0] is not None]
    if not due:
        return None
    _late, key, profile_dir, proxy, via = max(due, key=lambda f: f[0])
    try:
        proxy = playwright_proxy(proxy)
    except ValueError:
        proxy = None
    box = {}

    def work():
        box["r"] = renew_session(profile_dir, proxy)
        if via and box["r"] == DEAD:
            set_via_status(via["id"], "cần đăng nhập lại")
        _record(key, box["r"])
        name = via["name"] if via else "profile chính"
        db.add_log("info" if box["r"] != DEAD else "warn", f"Gia hạn phiên Facebook {name}: " + {
            OK: "còn đăng nhập.", DEAD: "ĐÃ VĂNG, cần đăng nhập lại."}.get(box["r"], "chưa kết luận, sẽ thử lại sau."))
        return "Đã gia hạn phiên."

    if _start("keepalive", "Đang gia hạn phiên ngầm…", work):
        return None
    return key, "started"


def keepalive_loop(stop):
    wait = FIRST_CHECK_SECONDS
    while not stop.wait(wait):
        try:
            keepalive_tick()
        except Exception as e:  # noqa: BLE001 - vòng nền không được chết
            db.add_log("warn", f"Gia hạn phiên lỗi: {str(e)[:200]}")
        wait = CHECK_SECONDS
