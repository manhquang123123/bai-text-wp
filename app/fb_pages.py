"""Số liệu, bài đã đăng và bình luận của các Page MÌNH quản lý, đọc/ghi bằng
chính token Page đó. Mọi thao tác ghi chỉ nhận mã bài thuộc đúng Page."""

import json
import re
import threading
import time
from datetime import datetime

import fb_api
import webapp_db as db

FEED_DAYS = 30
FEED_LIMIT = 50
TOKEN_TTL = 1800

_tokens = {}
_running = set()
_lock = threading.Lock()


def init():
    db.run("CREATE TABLE IF NOT EXISTS page_stats ("
           " page_db_id INTEGER PRIMARY KEY, data TEXT NOT NULL, ts INTEGER NOT NULL)")
    db.run("CREATE TABLE IF NOT EXISTS item_stats ("
           " item_id INTEGER PRIMARY KEY, data TEXT NOT NULL, ts INTEGER NOT NULL)")


def clean_error(err):
    return re.sub(r"access_token=[^&\s)'\"]+", "access_token=***", str(err))[:400]


def _access(page):
    """(token Page, cookies, proxies). ValueError nếu không lấy được token."""
    if not page["token"]:
        raise ValueError("Page chưa có token")
    proxies = fb_api.build_proxies(page["proxy"], page["protocol"])
    key = (page["id"], page["page_id"], page["token"])
    hit = _tokens.get(key)
    if hit and time.time() - hit[1] < TOKEN_TTL:
        return hit[0], page["cookies"], proxies
    result, err = fb_api.fetch_page_token(
        page["token"], page["cookies"], proxies, page["page_id"])
    if err:
        raise ValueError("không lấy được token Page: " + clean_error(err))
    _tokens[key] = (result[0], time.time())
    return result[0], page["cookies"], proxies


def _get(page, path, params):
    ok, data = fb_api.api_get(path, *_access(page), params, retries=1)
    if not ok:
        raise ValueError(clean_error(data))
    return data


def _post(page, path, data):
    ok, result = fb_api.api_post(path, *_access(page), data)
    if not ok:
        raise ValueError(clean_error(result))
    return result


def _own_post(page, post_id):
    post_id = str(post_id or "").strip()
    if not re.fullmatch(rf"{re.escape(str(page['page_id']))}_\d+", post_id):
        raise ValueError("mã bài không thuộc Page này")
    return post_id


def _own_comment(page, post_id, comment_id):
    short = _own_post(page, post_id).split("_")[1]
    comment_id = str(comment_id or "").strip()
    if not re.fullmatch(rf"{short}_\d+", comment_id):
        raise ValueError("bình luận không thuộc bài này")
    return comment_id


# ---------------- Số liệu ----------------

def _last(data):
    return {m.get("name"): m["values"][-1].get("value")
            for m in data.get("data", []) if m.get("values")}


def _sum(data):
    return {m.get("name"): sum(v["value"] for v in m.get("values") or []
                               if isinstance(v.get("value"), (int, float)))
            for m in data.get("data", [])}


def fetch_page_stats(page):
    pid = page["page_id"]
    d = _get(page, f"/{pid}", {"fields": "followers_count,fan_count"})
    out = {"followers": d.get("followers_count", d.get("fan_count"))}
    now = int(time.time())
    daily = {"period": "day", "since": now - 28 * 86400, "until": now}
    # Gọi từng nhóm riêng: Meta đổi tên 1 chỉ số thì không mất các số còn lại.
    groups = (
        (_last, {"period": "days_28"}, {
            "page_media_view": "views28", "page_total_media_view_unique": "viewers28",
            "page_post_engagements": "engage28"}),
        (_sum, daily, {"page_daily_follows": "follows28", "page_views_total": "visits28"}),
        (_sum, daily, {"page_daily_unfollows_unique": "unfollows28"}),
        (_last, {"period": "days_28"}, {"page_video_views": "videoviews28"}),
    )
    for reduce, params, names in groups:
        try:
            values = reduce(_get(page, f"/{pid}/insights",
                                 {"metric": ",".join(names), **params}))
        except ValueError as e:
            out["insight_error"] = str(e)[:200]
            continue
        for metric, key in names.items():
            out[key] = values.get(metric)
    return out


def fetch_post_stats(page, post_id):
    post_id = _own_post(page, post_id)
    d = _get(page, f"/{post_id}", {
        "fields": "reactions.summary(true).limit(0),comments.summary(true).limit(0),shares"})
    out = {"reactions": ((d.get("reactions") or {}).get("summary") or {}).get("total_count"),
           "comments": ((d.get("comments") or {}).get("summary") or {}).get("total_count"),
           "shares": (d.get("shares") or {}).get("count", 0)}
    try:
        m = _last(_get(page, f"/{post_id}/insights", {
            "metric": "post_media_view,post_total_media_view_unique,post_clicks"}))
        out.update(views=m.get("post_media_view"), clicks=m.get("post_clicks"),
                   viewers=m.get("post_total_media_view_unique"))
    except ValueError as e:
        out["insight_error"] = str(e)[:200]
    return out


_stats_lock = threading.Lock()
STATS_TTL = 1800      # số liệu bài đã đăng: làm mới nếu cũ hơn 30 phút
STATS_BATCH = 40


def item_stats():
    """{id bài: {số liệu, ts}} đã lưu."""
    return {r["item_id"]: {**json.loads(r["data"]), "ts": r["ts"]}
            for r in db.run("SELECT * FROM item_stats", fetch=True)}


def refresh_item_stats(force=False):
    """Lấy số liệu các bài đã đăng Facebook bằng token Page (chạy nền, 1 lần 1 luồng)."""
    if not _stats_lock.acquire(blocking=False):
        return False

    def work():
        try:
            have = item_stats()
            now = int(time.time())
            todo = [i for i in db.list_bai_text() if i["fb_post_id"]
                    and (force or now - have.get(i["id"], {}).get("ts", 0) > STATS_TTL)][:STATS_BATCH]
            for it in todo:
                page = db.get_page(it["dest_page_id"])
                if not page:
                    continue
                try:
                    data = fetch_post_stats(page, it["fb_post_id"])
                except Exception as e:           # token hết hạn, bài bị xoá trên FB...
                    data = {"error": clean_error(str(e))[:200]}
                db.run("INSERT OR REPLACE INTO item_stats (item_id, data, ts) VALUES (?,?,?)",
                       (it["id"], json.dumps(data), int(time.time())))
        finally:
            _stats_lock.release()
    threading.Thread(target=work, daemon=True).start()
    return True


def list_posts(page, days=FEED_DAYS, limit=FEED_LIMIT):
    """Bài thật trên Page (kể cả đăng tay), mới nhất trước."""
    out, after = [], None
    since = int(time.time()) - int(days) * 86400
    while len(out) < limit:
        params = {"fields": "id,message,story,created_time,permalink_url",
                  "since": since, "limit": min(limit, 50)}
        if after:
            params["after"] = after
        d = _get(page, f"/{page['page_id']}/feed", params)
        for p in d.get("data", []):
            try:
                ts = int(datetime.strptime(p.get("created_time") or "",
                                           "%Y-%m-%dT%H:%M:%S%z").timestamp())
            except ValueError:
                ts = 0
            out.append({"id": p.get("id"), "ts": ts, "link": p.get("permalink_url") or "",
                        "text": (p.get("message") or p.get("story") or "").strip()[:300]})
        after = ((d.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not d.get("data"):
            break
    return out[:limit]


def get_stats(page_db_id):
    row = db._one("SELECT * FROM page_stats WHERE page_db_id = ?", (page_db_id,))
    out = json.loads(row["data"]) if row else {"page": None, "posts": []}
    return {**out, "ts": row["ts"] if row else 0, "refreshing": page_db_id in _running}


def refresh(page):
    """Lấy số liệu mới từ Facebook (chậm: gọi riêng từng bài)."""
    stats = fetch_page_stats(page)
    posts = list_posts(page)
    for p in posts:
        try:
            p["stats"] = fetch_post_stats(page, p["id"])
        except ValueError as e:
            p["stats"] = {"insight_error": str(e)[:200]}
        time.sleep(0.3)
    db.run("INSERT INTO page_stats (page_db_id, data, ts) VALUES (?,?,?)"
           " ON CONFLICT(page_db_id) DO UPDATE SET data = excluded.data, ts = excluded.ts",
           (page["id"], json.dumps({"page": stats, "posts": posts}, ensure_ascii=False),
            int(time.time())))


def start_refresh(page):
    with _lock:
        if page["id"] in _running:
            return False
        _running.add(page["id"])

    def work():
        try:
            refresh(page)
        except Exception as e:  # noqa: BLE001 - luồng nền, báo qua nhật ký
            db.add_log("warn", f"[{page['name']}] Lấy số liệu Page lỗi: {clean_error(e)}")
        finally:
            _running.discard(page["id"])

    threading.Thread(target=work, daemon=True, name="page-stats").start()
    return True


# ---------------- Bài + bình luận trên Page của mình ----------------

def list_comments(page, post_id, limit=30):
    d = _get(page, f"/{_own_post(page, post_id)}/comments", {
        "fields": "id,from{name},message,created_time,like_count",
        "order": "reverse_chronological", "limit": max(1, min(int(limit), 100))})
    return [{"comment_id": c.get("id"), "from": (c.get("from") or {}).get("name") or "",
             "message": (c.get("message") or "")[:500], "time": c.get("created_time"),
             "likes": c.get("like_count")} for c in d.get("data", [])]


def comment(page, post_id, message, comment_id=None):
    """Page bình luận vào bài của mình, hoặc trả lời 1 bình luận ở bài đó."""
    message = str(message or "").strip()
    if not message:
        raise ValueError("nội dung bình luận rỗng")
    target = _own_comment(page, post_id, comment_id) if comment_id else _own_post(page, post_id)
    return _post(page, f"/{target}/comments", {"message": message[:8000]}).get("id")


def like_comment(page, post_id, comment_id):
    _post(page, f"/{_own_comment(page, post_id, comment_id)}/likes", {})


def hide_comment(page, post_id, comment_id, hidden=True):
    _post(page, f"/{_own_comment(page, post_id, comment_id)}", {"is_hidden": bool(hidden)})


def reschedule_post(page, post_id, ts=None):
    """Đổi giờ 1 bài đang hẹn trên Facebook; ts=None là đăng ngay."""
    _post(page, f"/{_own_post(page, post_id)}",
          {"scheduled_publish_time": int(ts)} if ts else {"is_published": True})


def edit_post(page, post_id, message):
    message = str(message or "").strip()
    if not message:
        raise ValueError("nội dung rỗng")
    _post(page, f"/{_own_post(page, post_id)}", {"message": message})


def delete_post(page, post_id):
    post_id = _own_post(page, post_id)
    ok, err = fb_api.delete_fb_object(post_id, *_access(page))
    if not ok:
        raise ValueError(clean_error(err))
    db.add_log("info", f"[{page['name']}] Đã xoá bài {post_id} trên Facebook.")
