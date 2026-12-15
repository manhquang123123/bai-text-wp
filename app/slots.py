"""Mốc giờ đăng: lịch mẫu trong ngày của từng Page, tìm khung trống, random
quanh mốc. Giữ nguyên cách tính của tool đăng bài."""

import random
import re
import time
from datetime import datetime, timedelta

import fb_api
import webapp_db as db

# Facebook bắt bài hẹn giờ phải cách hiện tại tối thiểu 10 phút.
FB_MIN_SCHEDULE_SECONDS = 10 * 60
# Mốc đã qua trong khoảng này (hàng đợi tắc) thì dời sang khung trống.
SLOT_GRACE_SECONDS = 2 * 3600

# Khung giờ mặc định — khớp DEFAULT_PRESET trong index.html và
# DEFAULT của cột pages.slot_preset.
DEFAULT_SLOT_PRESET = ["03:00", "09:00", "15:00", "21:00"]


def parse_preset(s):
    """Chuỗi preset của Page -> [HH:MM] đã chuẩn hóa, tăng dần, không
    trùng. Giống parsePreset() trong index.html (tách dấu phẩy, chỉ
    giữ dạng giờ), thêm kiểm tra khoảng giờ/phút. Rỗng hoặc không có
    giờ hợp lệ -> preset mặc định."""
    out = set()
    for part in str(s or "").split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", part)
        if not m:
            continue
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            out.add(f"{h:02d}:{mi:02d}")
    if not out:
        return list(DEFAULT_SLOT_PRESET)
    return sorted(out)


def bad_preset_parts(s):
    """Các mục sai trong chuỗi khung giờ (rỗng = hợp lệ hoặc để trống dùng mặc định)."""
    bad = []
    for part in str(s or "").split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", part)
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            bad.append(part)
    return bad


def find_next_free_slot(preset_times, occupied, now_dt, earliest_dt=None):
    """Khung giờ trống tiếp theo: cặp (slot_date, slot_time) đầu tiên
    sau earliest_dt (mặc định = now_dt, giờ Mỹ) mà không có trong
    occupied. Quét từng ngày theo thứ tự preset; hết ngày thì sang
    ngày sau."""
    if not preset_times:
        return None
    floor = earliest_dt or now_dt
    start_date = now_dt.date()
    for day_off in range(366):
        day = start_date + timedelta(days=day_off)
        date_s = day.isoformat()
        for t in preset_times:
            h, mi = int(t[:2]), int(t[3:5])
            cand = datetime(day.year, day.month, day.day, h, mi,
                            tzinfo=now_dt.tzinfo)
            if cand <= floor:
                continue
            if (date_s, t) in occupied:
                continue
            return (date_s, t)
    return None


def get_tz():
    return fb_api.get_tz(db.get_all_settings().get("us_tz")
                         or "America/New_York")


def now_info():
    """Giờ hiện tại theo múi giờ lên lịch (cho giao diện)."""
    now = datetime.now(get_tz())
    return {"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M"),
            "tz": db.get_all_settings().get("us_tz") or "America/New_York"}


def _jittered(marker):
    j = db.jitter_minutes()
    return marker + random.randint(-j * 60, j * 60) if j > 0 else marker


def marker_ts(slot_date, slot_time, tz):
    return int(datetime.strptime(f"{slot_date} {slot_time}", "%Y-%m-%d %H:%M")
               .replace(tzinfo=tz).timestamp())


def compute_slot_ts(slot_date, slot_time, tz):
    """Mốc ± random phút. 'now' -> 0 (đăng ngay)."""
    if (slot_time or "").lower() == "now" or not slot_date:
        return 0
    return _jittered(marker_ts(slot_date, slot_time, tz))


def next_free_slot(page, exclude_id=None):
    """(ngày, giờ) trống tiếp theo theo lịch mẫu của Page, hoặc None."""
    now = datetime.now(get_tz())
    earliest = now + timedelta(
        seconds=FB_MIN_SCHEDULE_SECONDS + db.jitter_minutes() * 60)
    return find_next_free_slot(
        parse_preset(page.get("slot_preset")),
        db.list_slot_pairs(page["id"], exclude_id=exclude_id), now, earliest)


def move_to_next_free_slot(item, page):
    """Dời bài sang khung trống tiếp theo. Trả về (ngày, giờ, ts) hoặc None."""
    found = next_free_slot(page, exclude_id=item["id"])
    if found is None:
        return None
    slot_ts = compute_slot_ts(found[0], found[1], get_tz())
    db.update_item(item["id"], slot_date=found[0], slot_time=found[1],
                   slot_ts=slot_ts)
    return (found[0], found[1], slot_ts)


def resolve(item, now_ts=None):
    """-> (giờ hẹn | None = đăng ngay, lỗi | None, ghi chú | None)."""
    now_ts = int(now_ts or time.time())
    if (item.get("slot_time") or "").lower() == "now" or not item.get("slot_date"):
        return None, None, None
    slot_ts = item.get("slot_ts") or 0
    if slot_ts <= now_ts:
        if now_ts - slot_ts <= SLOT_GRACE_SECONDS:
            return None, None, "giờ đăng đã qua (do hàng đợi tắc) — đăng ngay"
        return None, "giờ đăng đã qua quá 2 tiếng", None
    if slot_ts <= now_ts + FB_MIN_SCHEDULE_SECONDS:
        return None, None, "giờ đăng quá gần (<10 phút) — đăng ngay"
    return slot_ts, None, None
