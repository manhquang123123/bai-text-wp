"""Lệnh Gemini tự học và lịch chạy lệnh.

Lệnh đã học là các bước viết bằng lời, ghép từ tool có sẵn, KHÔNG phải mã chạy
được: Gemini đọc lại các bước rồi tự gọi tool, nên không thể vượt quyền tool."""

import re
import time
from datetime import datetime, timedelta

import webapp_db as db

MAX_COMMANDS = 100
MAX_SCHEDULES = 50
MISSED_SECONDS = 2 * 3600       # tool tắt quá lâu so với giờ hẹn thì bỏ lượt đó


def init():
    db.run("""CREATE TABLE IF NOT EXISTS agent_commands (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        description TEXT NOT NULL,
        steps TEXT NOT NULL,
        uses INTEGER NOT NULL DEFAULT 0,
        updated_at INTEGER NOT NULL)""")
    db.run("""CREATE TABLE IF NOT EXISTS agent_schedules (
        id INTEGER PRIMARY KEY,
        command TEXT NOT NULL,
        at_time TEXT NOT NULL DEFAULT '',
        days TEXT NOT NULL DEFAULT '',
        once_date TEXT NOT NULL DEFAULT '',
        every_hours REAL NOT NULL DEFAULT 0,
        next_run INTEGER NOT NULL,
        last_run INTEGER NOT NULL DEFAULT 0,
        last_result TEXT NOT NULL DEFAULT '',
        enabled INTEGER NOT NULL DEFAULT 1)""")


# ---------------- Lệnh đã học ----------------

def clean_name(name):
    name = re.sub(r"\s+", "-", str(name or "").strip().lstrip("/").lower())
    if not re.fullmatch(r"[\w\-]{1,40}", name):
        raise ValueError("tên lệnh 1-40 ký tự, chỉ gồm chữ, số, gạch nối")
    return name


def list_commands():
    return db.run("SELECT * FROM agent_commands ORDER BY name", fetch=True)


def save_command(name, description, steps):
    name, steps = clean_name(name), str(steps or "").strip()
    description = str(description or "").strip()
    if not description or not steps or len(description) > 300 or len(steps) > 4000:
        raise ValueError("cần mô tả (tối đa 300 ký tự) và các bước (tối đa 4000 ký tự)")
    known = {c["name"] for c in list_commands()}
    if name not in known and len(known) >= MAX_COMMANDS:
        raise ValueError(f"đã đủ {MAX_COMMANDS} lệnh — xoá bớt lệnh cũ")
    db.run("INSERT INTO agent_commands (name, description, steps, updated_at) VALUES (?,?,?,?)"
           " ON CONFLICT(name) DO UPDATE SET description = excluded.description,"
           " steps = excluded.steps, updated_at = excluded.updated_at",
           (name, description, steps, int(time.time())))
    return {"saved": name, "updated": name in known}


def use_command(name):
    name = clean_name(name)
    row = next((c for c in list_commands() if c["name"] == name), None)
    if not row:
        raise ValueError("chưa học lệnh này")
    db.run("UPDATE agent_commands SET uses = uses + 1 WHERE id = ?", (row["id"],))
    return {"name": name, "steps": row["steps"], "note": "giờ làm theo các bước này bằng tool"}


def delete_command(name):
    name = clean_name(name)
    if name not in {c["name"] for c in list_commands()}:
        raise ValueError("không có lệnh này")
    db.run("DELETE FROM agent_commands WHERE name = ?", (name,))


# ---------------- Lịch ----------------

def list_schedules():
    return db.run("SELECT * FROM agent_schedules ORDER BY enabled DESC, next_run", fetch=True)


def next_run(s, now=None):
    """Lần chạy kế tiếp (giờ máy), hoặc None nếu không còn lần nào."""
    now = now or time.time()
    if s["every_hours"]:
        return int(now + s["every_hours"] * 3600)
    if s["once_date"]:
        ts = datetime.strptime(f"{s['once_date']} {s['at_time']}", "%Y-%m-%d %H:%M").timestamp()
        return int(ts) if ts > now else None
    days = {int(d) for d in s["days"].split(",") if d}
    start = datetime.fromtimestamp(now)
    hour, minute = map(int, s["at_time"].split(":"))
    for offset in range(8):
        day = (start + timedelta(days=offset)).replace(hour=hour, minute=minute, second=0,
                                                       microsecond=0)
        if day.timestamp() > now and (not days or day.weekday() in days):
            return int(day.timestamp())
    return None


def add_schedule(command, at_time="", days=None, once_date="", every_hours=0):
    command = str(command or "").strip()
    if not 3 <= len(command) <= 2000:
        raise ValueError("lệnh cần 3-2000 ký tự")
    if len(list_schedules()) >= MAX_SCHEDULES:
        raise ValueError(f"đã đủ {MAX_SCHEDULES} lịch — xoá bớt lịch cũ")
    every_hours = float(every_hours or 0)
    days = sorted({int(d) for d in days or []})
    if every_hours:
        if at_time or once_date or days:
            raise ValueError("chọn 1 kiểu: every_hours, hoặc at_time")
        if not 0.5 <= every_hours <= 720:
            raise ValueError("every_hours từ 0.5 đến 720")
    else:
        try:
            at_time = datetime.strptime(str(at_time), "%H:%M").strftime("%H:%M")
            if once_date:
                once_date = datetime.strptime(str(once_date), "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            raise ValueError("at_time dạng HH:MM, once_date dạng YYYY-MM-DD")
        if any(d not in range(7) for d in days):
            raise ValueError("days từ 0 (thứ Hai) đến 6 (Chủ nhật)")
    s = {"command": command, "at_time": at_time or "", "days": ",".join(map(str, days)),
         "once_date": once_date or "", "every_hours": every_hours}
    s["next_run"] = next_run(s)
    if not s["next_run"]:
        raise ValueError("giờ hẹn đã qua")
    new_id = db.run(f"INSERT INTO agent_schedules ({', '.join(s)}) VALUES (?,?,?,?,?,?)",
                    tuple(s.values()))
    return {"schedule_id": new_id, "next_run_local": fmt(s["next_run"])}


def delete_schedule(schedule_id):
    if int(schedule_id) not in {s["id"] for s in list_schedules()}:
        raise ValueError("không thấy lịch này")
    db.run("DELETE FROM agent_schedules WHERE id = ?", (int(schedule_id),))


def set_enabled(schedule_id, enabled):
    s = next((x for x in list_schedules() if x["id"] == int(schedule_id)), None)
    if not s:
        raise ValueError("không thấy lịch này")
    upcoming = next_run(s) if enabled else s["next_run"]
    if not upcoming:
        raise ValueError("giờ hẹn đã qua")
    db.run("UPDATE agent_schedules SET enabled = ?, next_run = ? WHERE id = ?",
           (int(bool(enabled)), upcoming, s["id"]))


def take_due(now=None):
    """Các lịch tới giờ. Dời sang lần kế TRƯỚC khi chạy, để lượt lỗi hay tool
    tắt giữa chừng không làm lệnh chạy lặp."""
    now = now or time.time()
    due = []
    for s in list_schedules():
        if not s["enabled"] or s["next_run"] > now:
            continue
        upcoming = next_run(s, now)
        db.run("UPDATE agent_schedules SET next_run = ?, enabled = ? WHERE id = ?",
               (upcoming or s["next_run"], int(bool(upcoming)), s["id"]))
        if now - s["next_run"] > MISSED_SECONDS:
            save_result(s["id"], "Bỏ lượt này: tool không mở lúc tới giờ.")
            db.add_log("warn", f"Lịch #{s['id']} bỏ 1 lượt vì tool không mở lúc tới giờ.")
            continue
        due.append(s)
    return due


def save_result(schedule_id, text):
    db.run("UPDATE agent_schedules SET last_run = ?, last_result = ? WHERE id = ?",
           (int(time.time()), str(text)[:500], schedule_id))


def fmt(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else None
