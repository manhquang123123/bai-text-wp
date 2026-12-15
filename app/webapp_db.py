"""Tầng dữ liệu SQLite (chỉ thư viện chuẩn) cho tool Bài text + WordPress.

Bảng: pages (Page Facebook để đăng lại caption), bai_text (toàn bộ luồng:
chờ viết -> đang viết -> chờ duyệt -> đã duyệt/đã đăng WordPress, chờ giờ
đăng Facebook -> đã đăng), settings, logs, vias/via_cache (như tool video
mồi, cho via_pool.py chữa token Page khi chết).

Mỗi lần gọi mở connection riêng + khoá chung, an toàn giữa web server và
các luồng chạy nền."""

import os
import sqlite3
import threading
import time

import paths

DB_PATH = paths.data_path("webapp.db")
_LOCK = threading.RLock()

# Trạng thái 1 bài trong bảng bai_text.
STATUS_WAITING = "waiting"      # mới lấy caption, chờ Muse viết bài WP
STATUS_WRITING = "writing"      # đang nhờ Muse viết
STATUS_REVIEW = "review"        # đã viết xong, chờ duyệt (auto hoặc tay)
STATUS_QUEUED = "queued"        # đã đăng WordPress, chờ tới giờ đăng Facebook
STATUS_POSTED = "posted"        # đã đăng cả WordPress lẫn Facebook
STATUS_ERROR = "error"

DEFAULT_PRESET = "03:00,09:00,15:00,21:00"
DEFAULT_LANGUAGE = "English"       # thị trường mặc định: US
DEFAULT_WP_PROMPT = (
    "Below is the original caption from a Facebook post. Please expand it into a "
    "full-length blog post, maintaining the same tone and style. Elaborate on the "
    "narrative, add supporting details, and develop the content naturally\u2014much like "
    "a professional article or blog post\u2014rather than simply copying the original "
    "text. Please refrain from fabricating specific factual data, such as statistics, "
    "citations, or the names of real individuals.")
DEFAULT_CAPTION_PROMPT = (
    "Write the Facebook caption in {language}. If the original caption is already in "
    "{language}, copy it word for word without any change. Otherwise translate it "
    "faithfully into natural {language}, keeping the same tone, line breaks and meaning, "
    "without adding or removing information.")
# Bản mặc định cũ: ai chưa tự sửa thì chuyển sang bản mới khi mở tool.
OLD_DEFAULT_WP_PROMPTS = (
    "Dưới đây là caption gốc của 1 bài đăng Facebook. Hãy viết tiếp thành 1 bài "
    "blog hoàn chỉnh bằng đúng ngôn ngữ của caption: mở rộng câu chuyện, "
    "thêm chi tiết, diễn giải tự nhiên như 1 bài báo/blog thật — không chỉ "
    "chép lại nguyên văn caption. Không bịa thông tin xác thực kiểu số liệu "
    "thống kê, trích dẫn nguồn, tên người thật cụ thể.",)
DEFAULTS = {
    "us_tz": "America/New_York",
    "default_slot_preset": DEFAULT_PRESET,
    "slot_jitter_minutes": "30",
    "worker_autostart": "1",
    "scrape_headless": "1",          # chạy ẩn (cửa sổ ngoài màn hình)
    "scrape_block_media": "1",        # tắt tải ảnh/video/font khi cào
    "scrape_trim_dom": "1",           # dọn bài cũ khỏi trang khi cuộn
    "scrape_concurrent": "3",         # số Page cào cùng lúc (số luồng)
    "scrape_use_main": "1",           # dùng cả profile chính làm 1 luồng
    "scrape_keepalive_hours": "24",   # tự gia hạn phiên, 0 = tắt
    "scrape_proxy": "",
    "bai_text_auto_approve": "0",
    "bai_text_batch_size": "5",
    "bai_text_batch_cooldown_seconds": "180",
    "wp_url": "",
    "wp_user": "",
    "wp_app_password": "",
    "wp_status": "publish",
    "wp_proxy": "",
    "wp_proxy_protocol": "http",
    "wp_category": "",
    "wp_language": DEFAULT_LANGUAGE,
    "wp_caption_prompt": DEFAULT_CAPTION_PROMPT,
    "fbtool_token": "",
    "fbtool_app_id": "",
    "fbtool_app_secret": "",
    "fbtool_cookies": "",
    "fbtool_proxy": "",
    "wp_link_comment_enabled": "0",
    "wp_link_comment_text": "",
    "wp_write_prompt": DEFAULT_WP_PROMPT,
    "tg_enabled": "0",
    "tg_bot_token": "",
    "tg_chat_id": "",
    "ai_topic_niche": "",
    "ai_topic_batch_size": "5",
    "ai_autopilot_enabled": "0",
    "ai_autopilot_interval_hours": "24",
    "ai_autopilot_page_id": "",
    "ai_autopilot_last_run": "0",
    "gemini_api_key": "",
    "gemini_model": "gemini-3.6-flash",
    "gemini_agent_enabled": "0",
    "gemini_agent_interval_hours": "6",
    "gemini_agent_last_run": "0",
}
PAGE_FIELDS = ("name", "page_id", "token", "cookies", "proxy", "protocol",
               "slot_preset", "content_focus")
PAGE_INT_FIELDS = ("group_id", "wp_site_id", "paused")
WP_SITE_FIELDS = ("url", "user", "app_password", "proxy", "protocol", "status", "category", "language")
_BAI_TEXT_FIELDS = ("caption", "status", "wp_title", "wp_content",
                    "wp_post_id", "wp_post_url", "wp_error", "fb_post_id",
                    "fb_link", "slot_date", "slot_time", "slot_ts", "error",
                    "link_done", "link_tries", "auto_ok", "dest_page_id", "group_child",
                    "orig_caption", "link_due_ts", "bait_done", "link_checked_ts", "fb_live_ts")
MAX_LOGS = 2000


def run(sql, args=(), fetch=False):
    """Chạy 1 câu lệnh. fetch=True trả list dict, không thì lastrowid."""
    with _LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(sql, args)
            if fetch:
                return [dict(r) for r in cur.fetchall()]
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()


def _one(sql, args=()):
    rows = run(sql, args, fetch=True)
    return rows[0] if rows else None


def init_db():
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    run(f"""CREATE TABLE IF NOT EXISTS pages (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        page_id TEXT NOT NULL UNIQUE,
        token TEXT NOT NULL DEFAULT '',
        cookies TEXT NOT NULL DEFAULT '',
        proxy TEXT NOT NULL DEFAULT '',
        protocol TEXT NOT NULL DEFAULT 'http',
        slot_preset TEXT NOT NULL DEFAULT '{DEFAULT_PRESET}',
        content_focus TEXT NOT NULL DEFAULT '',
        token_state TEXT NOT NULL DEFAULT '',
        token_why TEXT NOT NULL DEFAULT '',
        token_checked_at INTEGER NOT NULL DEFAULT 0,
        heal_next_at INTEGER NOT NULL DEFAULT 0,
        heal_tries INTEGER NOT NULL DEFAULT 0,
        created_at INTEGER NOT NULL)""")
    run("""CREATE TABLE IF NOT EXISTS bai_text (
        id INTEGER PRIMARY KEY,
        post_id TEXT NOT NULL DEFAULT '',
        page_slug TEXT NOT NULL DEFAULT '',
        dest_page_id INTEGER NOT NULL,
        caption TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'scraped',
        topic TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'waiting',
        wp_title TEXT NOT NULL DEFAULT '',
        wp_content TEXT NOT NULL DEFAULT '',
        wp_post_id TEXT NOT NULL DEFAULT '',
        wp_post_url TEXT NOT NULL DEFAULT '',
        wp_error TEXT NOT NULL DEFAULT '',
        fb_post_id TEXT NOT NULL DEFAULT '',
        fb_link TEXT NOT NULL DEFAULT '',
        slot_date TEXT NOT NULL DEFAULT '',
        slot_time TEXT NOT NULL DEFAULT 'now',
        slot_ts INTEGER NOT NULL DEFAULT 0,
        error TEXT NOT NULL DEFAULT '',
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL)""")
    run("CREATE TABLE IF NOT EXISTS settings ("
        " key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')")
    run("CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY,"
        " ts INTEGER NOT NULL, level TEXT NOT NULL, msg TEXT NOT NULL)")
    # Via để dán thêm tay (token user + cookie), cho via_pool.py chữa token
    # Page khi chết — giống hệt cơ chế của tool video mồi.
    run("""CREATE TABLE IF NOT EXISTS vias (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL DEFAULT '',
        token TEXT NOT NULL,
        cookies TEXT NOT NULL DEFAULT '',
        proxy TEXT NOT NULL DEFAULT '',
        protocol TEXT NOT NULL DEFAULT 'http',
        created_at INTEGER NOT NULL)""")
    run("""CREATE TABLE IF NOT EXISTS via_cache (
        page_id TEXT PRIMARY KEY,
        page_name TEXT NOT NULL DEFAULT '',
        page_token TEXT NOT NULL,
        via_key TEXT NOT NULL DEFAULT '',
        via_label TEXT NOT NULL DEFAULT '',
        scanned_at INTEGER NOT NULL)""")
    run("""CREATE TABLE IF NOT EXISTS agent_messages (
        id INTEGER PRIMARY KEY,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at INTEGER NOT NULL)""")
    # Site WordPress thêm, ngoài site mặc định trong settings.
    run("""CREATE TABLE IF NOT EXISTS wp_sites (
        id INTEGER PRIMARY KEY,
        url TEXT NOT NULL,
        user TEXT NOT NULL DEFAULT '',
        app_password TEXT NOT NULL DEFAULT '',
        proxy TEXT NOT NULL DEFAULT '',
        protocol TEXT NOT NULL DEFAULT 'http',
        status TEXT NOT NULL DEFAULT 'publish',
        category TEXT NOT NULL DEFAULT '',
        language TEXT NOT NULL DEFAULT 'English')""")
    if "language" not in {r["name"] for r in run("PRAGMA table_info(wp_sites)", fetch=True)}:
        run("ALTER TABLE wp_sites ADD COLUMN language TEXT NOT NULL DEFAULT 'English'")
    # co_post = 1: duyệt bài ở 1 Page thì các Page cùng nhóm đăng theo.
    run("""CREATE TABLE IF NOT EXISTS page_groups (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        co_post INTEGER NOT NULL DEFAULT 0)""")
    run("CREATE TABLE IF NOT EXISTS site_comment_cfg (site_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    # Ảnh đại diện WordPress theo site (file ảnh nằm ở data/wp_image/).
    run("CREATE TABLE IF NOT EXISTS wp_images (site_id INTEGER PRIMARY KEY,"
        " enabled INTEGER NOT NULL DEFAULT 1)")
    run("CREATE TABLE IF NOT EXISTS wp_media (site_url TEXT NOT NULL, hash TEXT NOT NULL,"
        " media_id INTEGER NOT NULL, PRIMARY KEY (site_url, hash))")
    _migrate_bai_text_columns()
    _migrate_pages_columns()
    for old in OLD_DEFAULT_WP_PROMPTS:
        run("DELETE FROM settings WHERE key = 'wp_write_prompt' AND value = ?", (old,))


def _migrate_bai_text_columns():
    """Thêm cột mới vào bảng bai_text đã có sẵn (tool đã chạy từ trước khi
    có tính năng AI tự nghĩ chủ đề)."""
    cols = {r["name"] for r in run("PRAGMA table_info(bai_text)", fetch=True)}
    if "source" not in cols:
        run("ALTER TABLE bai_text ADD COLUMN source TEXT NOT NULL DEFAULT 'scraped'")
    if "topic" not in cols:
        run("ALTER TABLE bai_text ADD COLUMN topic TEXT NOT NULL DEFAULT ''")
    for name in ("link_done", "link_tries", "auto_ok", "group_child"):
        if name not in cols:
            run(f"ALTER TABLE bai_text ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0")
    if "bait_done" not in cols:         # bài đã đăng trước khi có comment tương tác thì khỏi bù
        run("ALTER TABLE bai_text ADD COLUMN bait_done INTEGER NOT NULL DEFAULT 0")
        run("UPDATE bai_text SET bait_done = 1")
    for name in ("link_due_ts", "link_checked_ts", "fb_live_ts"):
        if name not in cols:
            run(f"ALTER TABLE bai_text ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0")
            if name == "fb_live_ts":      # giờ bài lên Facebook (không bị đổi khi cập nhật dòng)
                run("UPDATE bai_text SET fb_live_ts = COALESCE(NULLIF(slot_ts, 0), updated_at)")
    if "orig_caption" not in cols:      # caption gốc trước khi Muse dịch/xào lại
        run("ALTER TABLE bai_text ADD COLUMN orig_caption TEXT NOT NULL DEFAULT ''")


def _migrate_pages_columns():
    cols = {r["name"] for r in run("PRAGMA table_info(pages)", fetch=True)}
    if "content_focus" not in cols:
        run("ALTER TABLE pages ADD COLUMN content_focus TEXT NOT NULL DEFAULT ''")
    for name in PAGE_INT_FIELDS:
        if name not in cols:
            run(f"ALTER TABLE pages ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0")


MAX_AGENT_MESSAGES = 500


def add_agent_message(role, content):
    run("INSERT INTO agent_messages (role, content, created_at) VALUES (?,?,?)",
       (role, content, int(time.time())))
    run("DELETE FROM agent_messages WHERE id NOT IN"
       " (SELECT id FROM agent_messages ORDER BY id DESC LIMIT ?)",
       (MAX_AGENT_MESSAGES,))


def list_agent_messages(limit=200):
    rows = run("SELECT * FROM agent_messages ORDER BY id DESC LIMIT ?",
              (limit,), fetch=True)
    return list(reversed(rows))


def clear_agent_messages():
    run("DELETE FROM agent_messages")


def set_token_state(page_db_id, state, why="", next_heal=0, bump_tries=False):
    """Ghi trạng thái token của Page. state: 'ok' | 'dead' | ''."""
    tries = "heal_tries = CASE WHEN ? THEN heal_tries + 1 ELSE heal_tries END"
    run(f"UPDATE pages SET token_state = ?, token_why = ?, token_checked_at = ?,"
        f" heal_next_at = ?, {tries} WHERE id = ?",
        (str(state or ""), str(why or ""), int(time.time()),
         int(next_heal or 0), 1 if bump_tries else 0, page_db_id))


def pages_to_heal(now=None):
    now = int(now or time.time())
    return run("SELECT * FROM pages WHERE token_state = 'dead' AND heal_next_at <= ?"
               " ORDER BY heal_next_at, id", (now,), fetch=True)


def dead_pages():
    return run("SELECT * FROM pages WHERE token_state = 'dead' ORDER BY id",
               fetch=True)


def resume_page(page_db_id):
    run("UPDATE pages SET token_state = 'ok', token_why = '', heal_next_at = 0,"
        " token_checked_at = ? WHERE id = ?", (int(time.time()), page_db_id))


# ---------------- Page ----------------

def list_pages():
    return run("SELECT p.*, COALESCE(g.name, '') AS group_name FROM pages p"
               " LEFT JOIN page_groups g ON g.id = p.group_id ORDER BY p.name, p.id",
               fetch=True)


def get_page(page_db_id):
    return _one("SELECT * FROM pages WHERE id = ?", (page_db_id,))


def get_page_by_fb_id(page_id):
    return _one("SELECT * FROM pages WHERE page_id = ?", (str(page_id),))


def add_page(fields):
    values = {k: str(fields.get(k) or "").strip() for k in PAGE_FIELDS}
    values["protocol"] = values["protocol"] or "http"
    values["slot_preset"] = (values["slot_preset"]
                             or get_all_settings().get("default_slot_preset")
                             or DEFAULT_PRESET)
    cols = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return run(f"INSERT INTO pages ({cols}, created_at) VALUES ({marks}, ?)",
               (*values.values(), int(time.time())))


def update_page(page_db_id, fields):
    values = {k: str(fields[k] or "").strip() for k in PAGE_FIELDS if k in fields}
    values |= {k: int(fields[k] or 0) for k in PAGE_INT_FIELDS if k in fields}
    if values:
        sets = ", ".join(f"{k} = ?" for k in values)
        run(f"UPDATE pages SET {sets} WHERE id = ?",
            (*values.values(), page_db_id))


def delete_page(page_db_id):
    run("DELETE FROM bai_text WHERE dest_page_id = ?", (page_db_id,))
    run("DELETE FROM pages WHERE id = ?", (page_db_id,))


# ---------------- Nhóm Page, site WordPress ----------------

def list_groups():
    return run("SELECT * FROM page_groups ORDER BY name", fetch=True)


def save_group(name, co_post, group_id=None):
    """Thêm (hoặc sửa khi có group_id). ValueError nếu tên trống/trùng."""
    name = str(name or "").strip()[:60]
    if not name:
        raise ValueError("tên nhóm không được để trống")
    try:
        if group_id:
            run("UPDATE page_groups SET name = ?, co_post = ? WHERE id = ?",
                (name, int(bool(co_post)), group_id))
            return group_id
        return run("INSERT INTO page_groups (name, co_post) VALUES (?,?)",
                   (name, int(bool(co_post))))
    except sqlite3.IntegrityError:
        raise ValueError("đã có nhóm tên này")


def delete_group(group_id):
    run("UPDATE pages SET group_id = 0 WHERE group_id = ?", (group_id,))
    run("DELETE FROM page_groups WHERE id = ?", (group_id,))


def co_post_pages(page):
    """Các Page khác cùng nhóm, nếu nhóm bật "Đăng chung"."""
    return run("SELECT p.* FROM pages p JOIN page_groups g ON g.id = p.group_id"
               " WHERE g.id = ? AND g.co_post = 1 AND p.id <> ? ORDER BY p.id",
               (page["group_id"], page["id"]), fetch=True)


def list_wp_sites():
    return run("SELECT * FROM wp_sites ORDER BY id", fetch=True)


def save_wp_site(fields, site_id=None):
    values = [str(fields.get(k) or "").strip() for k in WP_SITE_FIELDS]
    if site_id:
        sets = ", ".join(f"{k} = ?" for k in WP_SITE_FIELDS)
        run(f"UPDATE wp_sites SET {sets} WHERE id = ?", (*values, site_id))
        return site_id
    return run(f"INSERT INTO wp_sites ({', '.join(WP_SITE_FIELDS)})"
               f" VALUES ({', '.join('?' * len(values))})", tuple(values))


def delete_wp_site(site_id):
    run("UPDATE pages SET wp_site_id = 0 WHERE wp_site_id = ?", (site_id,))
    run("DELETE FROM wp_sites WHERE id = ?", (site_id,))


def wp_config(page=None):
    """Site WordPress của Page: site riêng nếu có, không thì site mặc định."""
    site = page and page["wp_site_id"] and _one(
        "SELECT * FROM wp_sites WHERE id = ?", (page["wp_site_id"],))
    if site:
        return site
    s = get_all_settings()
    return {"id": 0, "url": s["wp_url"], "user": s["wp_user"],
            "app_password": s["wp_app_password"], "proxy": s["wp_proxy"],
            "protocol": s["wp_proxy_protocol"], "status": s["wp_status"],
            "category": s["wp_category"], "language": s["wp_language"]}


# ---------------- Bài text (caption Reel -> FB text + WordPress) ----------------

def list_bai_text():
    return run("SELECT b.*, p.name AS page_name FROM bai_text b"
               " JOIN pages p ON p.id = b.dest_page_id ORDER BY b.id DESC",
               fetch=True)


def get_item(item_id):
    return _one("SELECT * FROM bai_text WHERE id = ?", (item_id,))


def add_item(dest_page_id, post_id, page_slug, caption):
    now = int(time.time())
    return run("INSERT INTO bai_text (dest_page_id, post_id, page_slug, caption,"
               " created_at, updated_at) VALUES (?,?,?,?,?,?)",
               (dest_page_id, post_id, page_slug, caption, now, now))


def add_topic_item(dest_page_id, topic):
    """Bài do AI tự nghĩ chủ đề rồi viết từ đầu — không có caption/Page nguồn."""
    now = int(time.time())
    return run("INSERT INTO bai_text (dest_page_id, topic, source,"
               " created_at, updated_at) VALUES (?,?,'ai_topic',?,?)",
               (dest_page_id, topic, now, now))


def add_direct_item(dest_page_id, caption, post_id="", page_slug=""):
    """Bài đăng thẳng Facebook: không qua Muse, không có bài WordPress.
    Để ở 'review' cho tới khi được xếp giờ, nên luồng viết bài không đụng tới."""
    now = int(time.time())
    return run("INSERT INTO bai_text (dest_page_id, caption, post_id, page_slug, source,"
               " status, created_at, updated_at) VALUES (?,?,?,?,'direct','review',?,?)",
               (dest_page_id, caption, post_id, page_slug, now, now))


def copy_item(item, dest_page_id):
    """Bản sao 1 bài (chung bài WordPress) cho Page khác cùng nhóm."""
    now = int(time.time())
    keys = ("post_id", "page_slug", "caption", "source", "topic", "status",
            "wp_title", "wp_content", "wp_post_id", "wp_post_url")
    return run(f"INSERT INTO bai_text (dest_page_id, {', '.join(keys)}, created_at,"
               f" updated_at) VALUES (?, {', '.join('?' * len(keys))}, ?, ?)",
               (dest_page_id, *(item[k] for k in keys), now, now))


def items_need_comments():
    """Bài đã lên Facebook trong 24 giờ qua còn thiếu comment tương tác hoặc comment link."""
    now = int(time.time())
    return run("SELECT * FROM bai_text WHERE status = ? AND fb_post_id <> ''"
               " AND (bait_done = 0 OR (link_done = 0 AND link_tries < 3 AND wp_post_url <> ''))"
               " AND COALESCE(NULLIF(fb_live_ts, 0), updated_at) BETWEEN ? AND ?"
               " ORDER BY id", (STATUS_POSTED, now - 86400, now), fetch=True)


def update_item(item_id, **fields):
    values = {k: v for k, v in fields.items() if k in _BAI_TEXT_FIELDS}
    if not values:
        return
    values["updated_at"] = int(time.time())
    sets = ", ".join(f"{k} = ?" for k in values)
    run(f"UPDATE bai_text SET {sets} WHERE id = ?", (*values.values(), item_id))


def delete_item(item_id):
    run("DELETE FROM bai_text WHERE id = ?", (item_id,))


def items_by_status(status, limit=None):
    sql = "SELECT * FROM bai_text WHERE status = ? ORDER BY id"
    args = [status]
    if limit:
        sql += " LIMIT ?"
        args.append(limit)
    return run(sql, tuple(args), fetch=True)


def recent_topics(limit=40):
    """Chủ đề AI đã dùng gần đây (để prompt lần sau tránh trùng lại)."""
    rows = run("SELECT topic FROM bai_text WHERE topic <> ''"
              " ORDER BY id DESC LIMIT ?", (limit,), fetch=True)
    return [r["topic"] for r in rows]


def used_post_ids():
    """ID các bài đã lấy caption làm bài text (để Cào bài Page đánh dấu 'used')."""
    return {r["post_id"] for r in run("SELECT DISTINCT post_id FROM bai_text"
                                      " WHERE post_id <> ''", fetch=True)}


def next_queued(exclude_page_ids=None):
    """Bài đã đăng WordPress, chờ đăng Facebook, giờ đăng sớm nhất trước.
    Bỏ qua Page đang tạm dừng (token chết)."""
    sql = ("SELECT b.* FROM bai_text b LEFT JOIN pages p ON p.id = b.dest_page_id"
           " WHERE b.status = ? AND COALESCE(p.token_state, '') <> 'dead'"
           " AND COALESCE(p.paused, 0) = 0")
    args = [STATUS_QUEUED]
    if exclude_page_ids:
        ids = list(exclude_page_ids)
        sql += f" AND b.dest_page_id NOT IN ({', '.join('?' * len(ids))})"
        args += ids
    sql += " ORDER BY b.slot_ts, b.id LIMIT 1"
    return _one(sql, tuple(args))


def list_slot_pairs(page_db_id, exclude_id=None):
    rows = run("SELECT id, slot_date, slot_time FROM bai_text WHERE dest_page_id = ?"
               " AND slot_date <> ''", (page_db_id,), fetch=True)
    return {(r["slot_date"], r["slot_time"]) for r in rows
            if r["id"] != exclude_id}


# ---------------- Via + cache token Page ----------------

VIA_FIELDS = ("name", "token", "cookies", "proxy", "protocol")


def list_vias():
    return run("SELECT * FROM vias ORDER BY id", fetch=True)


def get_via(via_id):
    return _one("SELECT * FROM vias WHERE id = ?", (via_id,))


def add_via(fields):
    values = {k: str(fields.get(k) or "").strip() for k in VIA_FIELDS}
    values["protocol"] = values["protocol"] or "http"
    return run("INSERT INTO vias (name, token, cookies, proxy, protocol,"
               " created_at) VALUES (?,?,?,?,?,?)",
               (values["name"], values["token"], values["cookies"],
                values["proxy"], values["protocol"], int(time.time())))


def update_via(via_id, fields):
    values = {k: str(fields[k] or "").strip() for k in VIA_FIELDS if k in fields}
    if not values:
        return
    sets = ", ".join(f"{k} = ?" for k in values)
    run(f"UPDATE vias SET {sets} WHERE id = ?", (*values.values(), via_id))


def delete_via(via_id):
    run("DELETE FROM vias WHERE id = ?", (via_id,))


def cache_put(page_id, page_name, page_token, via_key, via_label):
    run("INSERT INTO via_cache (page_id, page_name, page_token, via_key,"
        " via_label, scanned_at) VALUES (?,?,?,?,?,?)"
        " ON CONFLICT(page_id) DO UPDATE SET page_name = excluded.page_name,"
        " page_token = excluded.page_token, via_key = excluded.via_key,"
        " via_label = excluded.via_label, scanned_at = excluded.scanned_at",
        (str(page_id), page_name or "", page_token or "", via_key or "",
         via_label or "", int(time.time())))


def cache_get(page_id):
    return _one("SELECT * FROM via_cache WHERE page_id = ?", (str(page_id),))


def cache_all():
    return run("SELECT * FROM via_cache ORDER BY scanned_at DESC", fetch=True)


def cache_clear():
    run("DELETE FROM via_cache")


# ---------------- Cài đặt ----------------

def get_all_settings():
    out = dict(DEFAULTS)
    for r in run("SELECT key, value FROM settings", fetch=True):
        out[r["key"]] = r["value"]
    return out


def set_settings(values):
    """Chỉ nhận khoá đã biết; để trống = về mặc định."""
    for key, value in values.items():
        if key not in DEFAULTS:
            continue
        if str(value).strip() == "":
            run("DELETE FROM settings WHERE key = ?", (key,))
        else:
            run("INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)))


def jitter_minutes():
    try:
        return max(0, int(get_all_settings()["slot_jitter_minutes"]))
    except ValueError:
        return 30


# ---------------- Nhật ký ----------------

def add_log(level, msg):
    msg = (msg or "").strip()
    if not msg:
        return
    last = run("INSERT INTO logs (ts, level, msg) VALUES (?,?,?)",
               (int(time.time()), level, msg))
    run("DELETE FROM logs WHERE id <= ?", (last - MAX_LOGS,))


def list_logs(limit=200):
    rows = run("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,),
               fetch=True)
    return rows[::-1]


def clear_logs():
    run("DELETE FROM logs")
