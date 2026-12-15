"""Luồng chính: caption Reel đã cào -> (giữ nguyên) đăng lại Facebook dạng
text thuần + nhờ Muse viết tiếp caption thành 1 bài dài hơn, đăng lên
WordPress.

waiting -> writing (Muse đang viết bài WP) -> review (chờ duyệt, auto hoặc
tay) -> [đăng WordPress xong, xếp giờ Facebook] -> queued -> (worker.py đăng
Facebook) -> posted. Lỗi ở bước nào thì dừng ở 'error', xem error/wp_error để
biết lỗi bước nào."""

import re
import threading
import time

import muse2api_link
import slots
import telegram_notify
import webapp_db as db
import wp_api
import wp_image

TICK_SECONDS = 20
_TITLE_RE = re.compile(r"TIÊU_ĐỀ\s*:\s*(.+)")
_CAPTION_RE = re.compile(r"CAPTION_FB\s*:\s*(.+?)\s*\n\s*TIÊU_ĐỀ\s*:", re.S)
_SPLIT_MARK = "===NỘI_DUNG==="

_thread = None
_stop = threading.Event()
_publish_lock = threading.Lock()


def init():
    pass    # bảng bai_text đã được webapp_db.init_db() tạo


# ---------------- Thêm / xoá / sửa ----------------

def add(dest_page_id, reel_id, page_slug, caption):
    caption = (caption or "").strip()
    if not caption:
        raise ValueError("caption rỗng")
    if not db.get_page(dest_page_id):
        raise ValueError("không thấy Page đích")
    return db.add_item(dest_page_id, reel_id or "", page_slug or "", caption)


def add_direct(dest_page_id, caption, post_id="", page_slug="", now=False):
    """Đăng nguyên văn lên Facebook (bỏ qua Muse và WordPress), xếp vào khung
    giờ trống hoặc đăng ngay. Nhóm "đăng chung" thì các Page kia đăng theo."""
    caption, page = (caption or "").strip(), db.get_page(dest_page_id)
    if not caption:
        raise ValueError("nội dung rỗng")
    if not page:
        raise ValueError("không thấy Page đích")
    ids = []
    with _publish_lock:
        for p in (page, *db.co_post_pages(page)):
            item_id = db.add_direct_item(p["id"], caption, post_id, page_slug)
            _schedule(db.get_item(item_id), p, now)
            ids.append(item_id)
    return ids


def generate_topics(niche, n, avoid=None):
    """Nhờ Muse nghĩ ra n chủ đề mới trong 1 lĩnh vực — mỗi dòng trả về là
    1 chủ đề. Trả về list[str] (có thể ít hơn n nếu Muse trả thiếu).
    avoid (tuỳ chọn): các chủ đề đã dùng gần đây, để nhắc Muse đừng lặp lại."""
    niche = (niche or "").strip()
    if not niche:
        raise ValueError("chưa nhập lĩnh vực/định hướng")
    n = max(1, min(30, int(n or 5)))
    prompt = (f"Nghĩ ra {n} chủ đề bài viết MỚI, khác nhau, trong lĩnh vực:"
             f" \"{niche}\". Mỗi chủ đề 1 dòng, ngắn gọn (1 câu), không đánh"
             " số thứ tự, không thêm chữ nào khác ngoài danh sách chủ đề.")
    if avoid:
        sample = "\n".join(f"- {t}" for t in list(avoid)[:40])
        prompt += f"\n\nKHÔNG trùng/lặp lại các chủ đề đã dùng gần đây sau:\n{sample}"
    text, err, _usage = muse2api_link.chat(prompt)
    if err:
        raise ValueError(f"Muse nghĩ chủ đề lỗi: {err}")
    topics = [ln.strip(" -•\t") for ln in (text or "").splitlines() if ln.strip()]
    topics = [re.sub(r"^\d+[.)]\s*", "", t) for t in topics if t]
    if not topics:
        raise ValueError("Muse không trả về chủ đề nào — thử lại")
    return topics[:n]


def add_from_topics(dest_page_id, topics):
    if not db.get_page(dest_page_id):
        raise ValueError("không thấy Page đích")
    return [db.add_topic_item(dest_page_id, t) for t in topics if (t or "").strip()]


def add_one_topic(dest_page_id, topic):
    """Thêm 1 bài từ 1 chủ đề đơn lẻ (vd do Gemini Agent tự nghĩ ra)."""
    topic = (topic or "").strip()
    if not topic:
        raise ValueError("chủ đề rỗng")
    if not db.get_page(dest_page_id):
        raise ValueError("không thấy Page đích")
    return db.add_topic_item(dest_page_id, topic)


def delete(item_id):
    db.delete_item(item_id)


def remake(item_id):
    """Viết lại bài WordPress từ đầu (giữ nguyên caption gốc)."""
    item = db.get_item(item_id)
    if not item:
        raise ValueError("không thấy bài")
    if item["source"] == "direct":
        raise ValueError("bài đăng thẳng Facebook, Muse không viết — sửa nội dung hoặc chạy lại")
    db.update_item(item_id, status=db.STATUS_WAITING, wp_title="",
                   wp_content="", wp_error="", error="")


def retry(item_id):
    """Chạy lại bước đang lỗi: chưa có bài WP thì viết lại từ đầu; đã có bài
    WP (lỗi ở bước xếp giờ Facebook) thì chỉ xếp giờ lại."""
    item = db.get_item(item_id)
    if not item:
        raise ValueError("không thấy bài")
    if item["wp_post_id"] or item["source"] == "direct":
        db.update_item(item_id, status=db.STATUS_REVIEW, error="")
        _queue_for_facebook(db.get_item(item_id))
    else:
        db.update_item(item_id, status=db.STATUS_WAITING, error="", wp_error="")


def approve(item_id):
    """Duyệt tay: đăng WordPress + xếp giờ đăng Facebook."""
    item = db.get_item(item_id)
    if not item:
        raise ValueError("không thấy bài")
    if item["status"] != db.STATUS_REVIEW:
        raise ValueError("bài chưa ở trạng thái chờ duyệt")
    _queue_for_facebook(item)


# ---------------- Viết bài WordPress bằng Muse ----------------

def _lang_rule(language):
    return (f"\n\nTHỊ TRƯỜNG / NGÔN NGỮ BẮT BUỘC: {language}. Mọi phần trả lời (caption Facebook,"
            f" tiêu đề, nội dung bài) đều phải viết hoàn toàn bằng {language}, đúng cách nói của"
            " thị trường đó. Nếu nguồn đang ở ngôn ngữ khác thì dịch và viết lại tự nhiên, đừng"
            " giữ nguyên ngôn ngữ gốc.")


def _build_prompt(caption, language=""):
    base = (db.get_all_settings().get("wp_write_prompt")
           or db.DEFAULT_WP_PROMPT)
    language = language or db.DEFAULT_LANGUAGE
    base = base.replace("{language}", language)
    cap_rule = (db.get_all_settings().get("wp_caption_prompt") or db.DEFAULT_CAPTION_PROMPT
                ).replace("{language}", language).strip()
    return (f"{base}{_lang_rule(language)}\n\nCaption gốc:\n\"\"\"\n{caption}\n\"\"\"\n\n"
            "Trả lời ĐÚNG định dạng sau, không thêm chữ nào khác ngoài 3 phần này:\n"
            f"CAPTION_FB: <{cap_rule}>\n"
            f"TIÊU_ĐỀ: <tiêu đề bài viết, 1 dòng>\n{_SPLIT_MARK}\n"
            "<toàn bộ nội dung bài viết, có thể nhiều đoạn>")


def _build_prompt_topic(topic, language=""):
    base = db.get_all_settings()["wp_write_prompt"]
    if base == db.DEFAULT_WP_PROMPT:    # prompt mặc định nói về caption gốc
        base = ("Hãy viết 1 bài blog hoàn chỉnh, tự nhiên, có chi tiết cụ thể. Không bịa"
                " số liệu thống kê, trích dẫn nguồn hay tên người thật.")
    language = language or db.DEFAULT_LANGUAGE
    base = base.replace("{language}", language) + _lang_rule(language)
    return (f"{base}\n\nChủ đề cần viết:\n\"\"\"\n{topic}\n\"\"\"\n\n"
           "Đây là bài viết MỚI hoàn toàn (không có caption gốc nào) — tự"
           " viết cả caption Facebook lẫn bài WordPress từ chủ đề trên."
           " Trả lời ĐÚNG định dạng sau, không thêm chữ nào khác ngoài 3"
           " phần này:\nCAPTION_FB: <caption Facebook ngắn gọn, 1 đoạn, hợp"
           f" để đăng status Facebook>\nTIÊU_ĐỀ: <tiêu đề bài viết, 1"
           f" dòng>\n{_SPLIT_MARK}\n<toàn bộ nội dung bài viết, có thể"
           " nhiều đoạn>")


def _parse(text):
    """-> (title, content) hoặc (None, None) nếu không đúng định dạng."""
    if _SPLIT_MARK not in text:
        return None, None
    head, _, body = text.partition(_SPLIT_MARK)
    m = _TITLE_RE.search(head)
    title = m.group(1).strip() if m else ""
    content = body.strip()
    if not title or not content:
        return None, None
    return title, content


def _parse_topic(text, require_caption=True):
    """-> (caption, title, content) hoặc (None, None, None)."""
    title, content = _parse(text)
    if title is None:
        return None, None, None
    head = text.partition(_SPLIT_MARK)[0]
    m = _CAPTION_RE.search(head)
    caption = m.group(1).strip() if m else ""
    if not caption and require_caption:
        return None, None, None
    return caption, title, content


def _write_one(item):
    db.update_item(item["id"], status=db.STATUS_WRITING)
    is_topic = item.get("source") == "ai_topic"
    language = (db.wp_config(db.get_page(item["dest_page_id"])).get("language") or "").strip() or db.DEFAULT_LANGUAGE
    prompt = (_build_prompt_topic(item["topic"], language) if is_topic
              else _build_prompt(item["caption"], language))
    text, err, _usage = muse2api_link.chat(prompt)
    if err:
        db.update_item(item["id"], status=db.STATUS_ERROR,
                       wp_error=f"Muse viết bài lỗi: {err}")
        db.add_log("error", f"#{item['id']} Muse viết bài WordPress lỗi: {err}")
        telegram_notify.notify(f"❌ #{item['id']} Muse viết bài WordPress lỗi: {err}"[:500])
        return
    extra = {}
    caption, title, content = _parse_topic(text or "", require_caption=is_topic)
    if title is not None and caption:      # bài cào: Muse không trả caption thì giữ caption gốc
        extra["caption"] = caption
        if not is_topic and not item["orig_caption"]:
            extra["orig_caption"] = item["caption"]
    if title is None:
        db.update_item(item["id"], status=db.STATUS_ERROR,
                       wp_error="Muse trả lời sai định dạng, không tách được "
                                "tiêu đề/nội dung — bấm Viết lại để thử lại.")
        db.add_log("error", f"#{item['id']} Muse trả lời sai định dạng.")
        return
    db.update_item(item["id"], status=db.STATUS_REVIEW, wp_title=title,
                   wp_content=content, wp_error="", **extra)
    db.add_log("info", f"#{item['id']} Đã viết xong bài WordPress — chờ duyệt.")
    if db.get_all_settings()["bai_text_auto_approve"] == "1" or db.get_item(item["id"])["auto_ok"]:
        try:
            _queue_for_facebook(db.get_item(item["id"]))
        except Exception as e:  # noqa: BLE001 - lỗi tự duyệt không chặn các bài khác
            db.add_log("error", f"#{item['id']} tự duyệt lỗi: {e}")


# ---------------- Đăng WordPress + xếp giờ Facebook ----------------

def _queue_for_facebook(item):
    # Web, Telegram và Gemini có thể cùng duyệt 1 bài: chỉ đăng 1 lần.
    with _publish_lock:
        item = db.get_item(item["id"])
        if not item or item["status"] != db.STATUS_REVIEW:
            return
        page = db.get_page(item["dest_page_id"])
        # Đã đăng WordPress rồi, hoặc bài không cần WordPress: chỉ xếp giờ.
        if item["wp_post_id"] or item["source"] == "direct":
            _schedule(item, page)
            return
        post_id, post_url, err = wp_image.create_post(
            db.wp_config(page), item["wp_title"], item["wp_content"])
        if err:
            db.update_item(item["id"], status=db.STATUS_ERROR, wp_error=err)
            db.add_log("error", f"#{item['id']} đăng WordPress lỗi: {err}")
            telegram_notify.notify(f"❌ #{item['id']} đăng WordPress lỗi: {err}"[:500])
            return
        db.update_item(item["id"], wp_post_id=str(post_id), wp_post_url=post_url or "",
                       wp_error="")
        item = db.get_item(item["id"])
        same, rewrite = _split_group(item, page)
        copies = [(db.copy_item(item, other["id"]), other) for other in same]
        _schedule(item, page)
        for copy_id, other in copies:
            _schedule(db.get_item(copy_id), other)
        for other in rewrite:
            _rewrite_for(item, other)


def _market(page):
    cfg = db.wp_config(page)
    return str(cfg["url"]).rstrip("/").lower(), (cfg.get("language") or db.DEFAULT_LANGUAGE).strip().lower()


def _split_group(item, page):
    """Các Page cùng nhóm "đăng chung": (dùng chung bài WP được, phải viết lại).
    Page khác site hoặc khác ngôn ngữ thì Muse viết lại caption + bài WP riêng cho nó.
    Bài sinh ra từ nhóm thì không lan tiếp, tránh đăng vòng."""
    if item["group_child"]:
        return [], []
    mine = _market(page)
    same, rewrite = [], []
    for other in db.co_post_pages(page):
        (same if _market(other) == mine else rewrite).append(other)
    return same, rewrite


def _rewrite_for(item, other):
    """Thêm bài mới cho Page thị trường khác: Muse viết lại bằng ngôn ngữ site của Page đó,
    tự đăng WordPress + xếp giờ khi viết xong (vì bài gốc đã được duyệt)."""
    if item["source"] == "ai_topic":
        new_id = db.add_topic_item(other["id"], item["topic"])
    else:
        new_id = db.add_item(other["id"], item["post_id"], item["page_slug"],
                             item["orig_caption"] or item["caption"])
    db.update_item(new_id, auto_ok=1, group_child=1)
    db.add_log("info", f"#{item['id']} Page {other['name']} cùng nhóm nhưng khác site/ngôn ngữ"
                       f" — Muse viết lại riêng (#{new_id}).")


def _schedule(item, page, now=False):
    slot_date, slot_time, slot_ts = "", "now", 0
    found = None if now else slots.next_free_slot(page)
    if found:
        slot_date, slot_time = found
        slot_ts = slots.compute_slot_ts(slot_date, slot_time, slots.get_tz())
    db.update_item(item["id"], status=db.STATUS_QUEUED, slot_date=slot_date,
                   slot_time=slot_time, slot_ts=slot_ts, error="")
    when = f"lúc {slot_time} {slot_date}" if slot_date else "ngay"
    what = f"Đã có bài WordPress ({item['wp_post_url']})" if item["wp_post_url"] else "Bài đăng thẳng"
    db.add_log("info", f"#{item['id']} {what} — đăng lên Page {page['name']} {when}.")


# ---------------- Tự động (AI tự nghĩ chủ đề định kỳ) ----------------

def autopilot_tick():
    """Tới giờ thì tự nghĩ chủ đề mới + thêm bài, không cần bấm tay. Gọi mỗi
    lượt chạy nền — tự kiểm tra đã đủ thời gian (ai_autopilot_interval_hours)
    kể từ lần chạy trước chưa."""
    s = db.get_all_settings()
    if s.get("ai_autopilot_enabled") != "1":
        return
    niche = (s.get("ai_topic_niche") or "").strip()
    page_id = (s.get("ai_autopilot_page_id") or "").strip()
    if not niche or not page_id:
        return
    try:
        interval_hours = max(0.1, float(s.get("ai_autopilot_interval_hours") or 24))
    except ValueError:
        interval_hours = 24
    last_run = int(s.get("ai_autopilot_last_run") or 0)
    if time.time() - last_run < interval_hours * 3600:
        return
    page = db.get_page(page_id)
    if not page:
        db.add_log("error", "Autopilot: Page đích không còn tồn tại — đã tắt tự động.")
        db.set_settings({"ai_autopilot_enabled": "0"})
        return
    # Ghi giờ chạy NGAY trước khi gọi Muse, để lỡ lỗi/treo cũng không lặp lại
    # liên tục ở lượt chạy nền kế tiếp (mỗi TICK_SECONDS giây).
    db.set_settings({"ai_autopilot_last_run": str(int(time.time()))})
    try:
        n = int(s.get("ai_topic_batch_size") or 5)
    except ValueError:
        n = 5
    try:
        topics = generate_topics(niche, n, avoid=db.recent_topics(40))
        ids = add_from_topics(page["id"], topics)
    except ValueError as e:
        db.add_log("error", f"Autopilot lỗi: {e}")
        telegram_notify.notify(f"❌ Autopilot (tự nghĩ chủ đề) lỗi: {e}"[:500])
        return
    db.add_log("info", f"Autopilot: đã tự tạo {len(ids)} bài mới ({niche}) cho"
                       f" Page {page['name']}.")
    telegram_notify.notify(f"✨ Autopilot: đã tự tạo {len(ids)} bài mới chủ đề"
                           f" \"{niche}\" cho Page {page['name']}.")


# ---------------- Chạy nền ----------------

def tick():
    """1 lượt: viết tối đa batch_size bài đang 'waiting'. True = vẫn còn bài."""
    settings = db.get_all_settings()
    try:
        batch = max(1, int(settings.get("bai_text_batch_size") or 5))
    except ValueError:
        batch = 5
    for item in db.items_by_status(db.STATUS_WAITING, limit=batch):
        if _stop.is_set():
            return False
        _write_one(item)
    return bool(db.items_by_status(db.STATUS_WAITING, limit=1))


def _loop():
    while not _stop.is_set():
        try:
            if tick():      # còn bài: nghỉ giữa 2 đợt
                _stop.wait(int(db.get_all_settings()["bai_text_batch_cooldown_seconds"]))
        except Exception as e:  # noqa: BLE001 - 1 lượt lỗi không dừng hẳn luồng nền
            db.add_log("error", f"Bài text: lượt chạy nền lỗi: {e}")
        try:
            autopilot_tick()
        except Exception as e:  # noqa: BLE001
            db.add_log("error", f"Autopilot: lượt chạy nền lỗi: {e}")
        _stop.wait(TICK_SECONDS)


def start():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    for item in db.items_by_status(db.STATUS_WRITING):  # tool tắt lúc đang viết
        db.update_item(item["id"], status=db.STATUS_WAITING)
    _thread = threading.Thread(target=_loop, daemon=True, name="bai-text")
    _thread.start()


def stop():
    _stop.set()
