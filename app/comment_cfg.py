"""Cấu hình bình luận + chèn chữ khi đăng Facebook, riêng cho từng site WordPress
(mỗi thị trường một bộ mẫu bằng ngôn ngữ của nó). site_id 0 = site mặc định."""

import json

import webapp_db as db

DEFAULT_LINK_POOL = [
    "**The full story is now available!** 🎉 Enjoy! ❤️\nFULL ENDING 👇\n{link}",
    "**PART 2 — THE ENDING is live!** 👇 Tap the blue link below to read how it all ends. ❤️\n{link}",
    "The wait is over — **the complete story is here!** 📖 Tap the link below for the full ending. ❤️\nFULL STORY 👇\n{link}",
    "**The ending you've been waiting for!** 🎬 Read the full conclusion here 👇\n{link}",
    "It's here! **The FULL STORY with the ending** — tap the blue link below to keep reading. ❤️📖\n{link}",
    "**The complete story just dropped!** 👇 Follow the blue link to read the ending from start to finish.\n{link}",
    "You asked for it — **here's the full ending!** 🎉 Tap the link below to read the whole story. ❤️\n{link}",
    "**FULL ENDING now available!** 📖👇 Tap the blue link to read how it ends.\n{link}",
]
DEFAULT_BAIT_POOL = [
    "What would you have done in this situation? Tell us in the comments 👇",
    "Which part of this story surprised you the most?",
    "Honestly, who was in the wrong here? Share your thoughts below 👇",
    "Have you ever been in a situation like this? We'd love to hear your story.",
    "Did you see that twist coming? Let us know what you were thinking while reading.",
    "What do you think happens next? Share your guess below — the full story is coming in the comments.",
    "If you were in their shoes, how would you have reacted?",
    "Whose side are you on? Tell us why in the comments 👇",
    "Be honest — would you have forgiven them? Tell us your answer below 👇",
    "What was the moment you knew something was off? Share it in the comments.",
    "Who do you feel sorry for the most in this story, and why?",
    "Would you have stayed or walked away? Let us know what you think 👇",
    "Has anyone here gone through something like this? Share your experience below.",
    "What would you say to them if you could talk to them right now?",
    "Tell us in the comments: was that the right call, or the biggest mistake?",
    "What's the one detail in this story that stuck with you? We're curious 👇",
]
DEFAULT_EXTRA = "Detail below👇"

DEFAULTS = {
    "link_on": 0, "link_min": 180, "link_max": 420,          # gắn link sau min–max phút (random mỗi bài)
    "smart_on": 0, "smart_check": 30,                        # 30 phút xem 1 lần: có tương tác thì gắn link luôn
    "smart_likes": 5, "smart_comments": 3,
    "bait_on": 0, "bait_delay": 30,                          # giây sau khi bài lên
    "extra_on": 0, "extra_text": DEFAULT_EXTRA,
}
INT_RANGES = {"link_min": (0, 2880), "link_max": (0, 2880), "smart_check": (5, 720),
              "smart_likes": (0, 100000), "smart_comments": (0, 100000), "bait_delay": (0, 3600)}
BOOLS = ("link_on", "smart_on", "bait_on", "extra_on")
MAX_ITEMS, MAX_LEN = 40, 1000


def init():
    # Bản đầu từng lưu nhầm "Full story: {link}" làm mẫu riêng: bỏ đi để dùng 8 mẫu mặc định.
    for row in db.run("SELECT site_id, data FROM site_comment_cfg", fetch=True):
        try:
            data = json.loads(row["data"])
        except ValueError:
            continue
        if data.get("link_pool") == ["Full story: {link}"]:
            del data["link_pool"]
            db.run("UPDATE site_comment_cfg SET data = ? WHERE site_id = ?", (json.dumps(data), row["site_id"]))
    # Người dùng cũ: giữ cài đặt bình luận link toàn cục cho site mặc định.
    if not db.run("SELECT 1 FROM site_comment_cfg WHERE site_id = 0", fetch=True):
        s = db.get_all_settings()
        if s["wp_link_comment_enabled"] == "1":
            data = {"link_on": 1}
            old = s["wp_link_comment_text"]
            if "{link}" in old and old != "Full story: {link}":
                data["link_pool"] = [old]
            db.run("INSERT INTO site_comment_cfg (site_id, data) VALUES (0, ?)", (json.dumps(data),))


def _raw(site_id):
    rows = db.run("SELECT data FROM site_comment_cfg WHERE site_id = ?", (int(site_id),), fetch=True)
    try:
        return json.loads(rows[0]["data"]) if rows else {}
    except ValueError:
        return {}


def get(site_id):
    raw = _raw(site_id)
    cfg = {**DEFAULTS, **{k: raw[k] for k in DEFAULTS if k in raw}}
    cfg["link_pool"] = [t for t in raw.get("link_pool") or [] if "{link}" in t] or list(DEFAULT_LINK_POOL)
    cfg["bait_pool"] = [t for t in raw.get("bait_pool") or [] if t.strip()] or list(DEFAULT_BAIT_POOL)
    cfg["link_custom"] = bool(raw.get("link_pool"))
    cfg["bait_custom"] = bool(raw.get("bait_pool"))
    return cfg


def for_page(page):
    return get(db.wp_config(page)["id"])


def _pool(value, need_link):
    if not isinstance(value, list):
        raise ValueError("danh sách mẫu không hợp lệ")
    out = [str(t).strip() for t in value if str(t).strip()]
    if len(out) > MAX_ITEMS or any(len(t) > MAX_LEN for t in out):
        raise ValueError(f"tối đa {MAX_ITEMS} mẫu, mỗi mẫu dưới {MAX_LEN} ký tự")
    if need_link and any("{link}" not in t for t in out):
        raise ValueError("mỗi mẫu comment link phải chứa {link}")
    return out


def save(site_id, data):
    """Lưu các khoá có trong data. Pool trống = dùng lại mặc định."""
    raw = _raw(site_id)
    for k in BOOLS:
        if k in data:
            raw[k] = 1 if data[k] in (1, "1", True) else 0
    for k, (lo, hi) in INT_RANGES.items():
        if k in data:
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                raise ValueError(f"{k} phải là số")
            if not lo <= v <= hi:
                raise ValueError(f"{k} phải từ {lo} đến {hi}")
            raw[k] = v
    if "extra_text" in data:
        text = str(data["extra_text"]).strip()
        if len(text) > 500:
            raise ValueError("chữ chèn cuối bài tối đa 500 ký tự")
        raw["extra_text"] = text
    if "link_pool" in data:
        raw["link_pool"] = _pool(data["link_pool"], True)
    if "bait_pool" in data:
        raw["bait_pool"] = _pool(data["bait_pool"], False)
    cfg = {**DEFAULTS, **raw}
    if cfg["link_max"] < cfg["link_min"]:
        raise ValueError("số phút tối đa phải lớn hơn hoặc bằng tối thiểu")
    db.run("INSERT OR REPLACE INTO site_comment_cfg (site_id, data) VALUES (?, ?)", (int(site_id), json.dumps(raw)))


def delete(site_id):
    db.run("DELETE FROM site_comment_cfg WHERE site_id = ?", (int(site_id),))


def translate(site_id, which):
    """Nhờ Muse dịch bộ mẫu hiện tại sang ngôn ngữ của site (giữ {link}, emoji, định dạng)."""
    import muse2api_link
    if which not in ("link", "bait"):
        raise ValueError("chọn link hoặc bait")
    language = (db.wp_config({"wp_site_id": site_id} if site_id else None).get("language") or db.DEFAULT_LANGUAGE).strip()
    pool = get(site_id)[f"{which}_pool"]
    prompt = (f"Translate every item of this JSON array of Facebook comment templates into {language}, "
              "natural for native readers. Keep emoji, **bold** marks and line breaks, and keep the "
              "{link} placeholder exactly unchanged where it appears. Reply with ONLY a JSON array of "
              f"strings, exactly {len(pool)} items in the same order, no explanation.\n\n"
              + json.dumps(pool, ensure_ascii=False))
    text, err, _usage = muse2api_link.chat(prompt)
    if err:
        raise ValueError(f"Muse lỗi: {err}")
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.index("["):] if "[" in text else text
    try:
        out = json.loads(text[text.index("["):text.rindex("]") + 1])
        out = _pool(out, which == "link")
    except (ValueError, TypeError):
        raise ValueError("Muse trả lời sai định dạng, thử lại")
    if len(out) != len(pool):
        raise ValueError("Muse dịch thiếu/thừa mẫu, thử lại")
    return out
