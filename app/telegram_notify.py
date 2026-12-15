"""Báo trạng thái qua Telegram (lỗi đăng Facebook, lỗi WordPress, Page bị
tạm dừng...) + nhận tin nhắn 2 chiều để gemini_agent.py dùng làm kênh ra
lệnh cho AI Agent (get_updates/send_message). Không có bộ lệnh /cmd cố định
kiểu telegram_bot.py của tool video mồi — mọi tin nhắn chat (không phải
lệnh) đều được coi là 1 câu hỏi/yêu cầu gửi thẳng cho Gemini xử lý."""

import threading
import time

import requests

import webapp_db as db

API = "https://api.telegram.org/bot{token}/{method}"
HTTP_TIMEOUT = 15

_notify_lock = threading.Lock()
_notify_batch = None  # {"msg_id", "started", "lines": [...], "extra": int}
# Lỗi dồn dập (vd cả Page bị checkpoint) không nên mỗi lỗi 1 tin — tin đến
# trong khoảng này (giây) kể từ tin lỗi gần nhất thì SỬA THẲNG tin đó.
NOTIFY_BATCH_WINDOW_SECONDS = 300
NOTIFY_BATCH_MAX_LINES = 12


def _cfg():
    s = db.get_all_settings()
    return s.get("tg_enabled") == "1", s.get("tg_bot_token") or "", s.get("tg_chat_id") or ""


def _call(token, method, http_timeout=HTTP_TIMEOUT, **params):
    try:
        r = requests.post(API.format(token=token, method=method), json=params,
                          timeout=http_timeout)
        return r.json()
    except (requests.RequestException, ValueError) as e:
        db.add_log("warn", f"Telegram: {method} lỗi — {str(e).replace(token, '***')}")
        return None


def send(text):
    """Gửi tin riêng (không gộp vào tin cũ như notify()), tự cắt tin dài."""
    enabled, token, chat_id = _cfg()
    if enabled and token and chat_id:
        for i in range(0, len(text), 4000):
            _call(token, "sendMessage", chat_id=chat_id, text=text[i:i + 4000])


def typing():
    _enabled, token, chat_id = _cfg()
    _call(token, "sendChatAction", chat_id=chat_id, action="typing")


def get_updates(token, offset, timeout=25):
    """Long-poll lấy tin nhắn mới kể từ offset. Lỗi thì trả về None."""
    data = _call(token, "getUpdates", http_timeout=timeout + 10,
                offset=offset, timeout=timeout, limit=10)
    if data is None:
        return None
    if not data.get("ok"):
        why = data.get("description") or ""
        if data.get("error_code") == 409:
            why += " — bot này đang được tool khác dùng, hãy tạo bot riêng"
        db.add_log("warn", f"Telegram: không nhận được tin nhắn — {why}")
        return None
    return data.get("result") or []


def notify(text):
    """Gọi từ nơi khác trong tool để báo trạng thái. Im lặng bỏ qua nếu
    chưa bật/cấu hình Telegram; lỗi gửi không được chặn luồng gọi nó."""
    enabled, token, chat_id = _cfg()
    if not (enabled and token and chat_id):
        return
    global _notify_batch
    now = time.time()
    with _notify_lock:
        batch = _notify_batch
        if batch is not None and (now - batch["started"]) < NOTIFY_BATCH_WINDOW_SECONDS:
            lines = batch["lines"] + [text]
            extra = batch["extra"] + max(0, len(lines) - NOTIFY_BATCH_MAX_LINES)
            lines = lines[-NOTIFY_BATCH_MAX_LINES:]
            body = "\n\n".join(lines)
            if extra:
                body += f"\n\n…và {extra} tin khác."
            data = _call(token, "editMessageText", chat_id=chat_id,
                        message_id=batch["msg_id"], text=body[:4000])
            if data is not None and data.get("ok"):
                batch["lines"], batch["extra"] = lines, extra
                return
        data = _call(token, "sendMessage", chat_id=chat_id, text=text[:4000])
        msg_id = (data or {}).get("result", {}).get("message_id") if data and data.get("ok") else None
        _notify_batch = ({"msg_id": msg_id, "started": now, "lines": [text], "extra": 0}
                        if msg_id else None)


def test_send(token, chat_id):
    """Gửi thử để xác nhận Token/Chat ID đúng. Trả về lỗi | None."""
    data = _call(token, "sendMessage", chat_id=chat_id,
                text="✅ Tool Bài text + WordPress đã kết nối Telegram.")
    if data is None:
        return "không gọi được Telegram (kiểm tra mạng / Token)"
    if not data.get("ok"):
        return str(data.get("description") or "Token hoặc Chat ID sai")
    return None


def find_chat_id(token):
    """Lấy Chat ID từ tin nhắn gần nhất đã gửi cho bot. Trả về (chat_id|None, lỗi|None)."""
    data = _call(token, "getUpdates", limit=1, offset=-1)
    if data is None:
        return None, "không gọi được Telegram — kiểm tra Token"
    if not data.get("ok"):
        return None, str(data.get("description") or "Token sai")
    results = data.get("result") or []
    if not results:
        return None, "chưa thấy tin nhắn nào — mở Telegram, nhắn bất kỳ gì cho bot rồi bấm lại"
    chat = ((results[-1].get("message") or {}).get("chat")) or {}
    if chat.get("id") is None:
        return None, "không đọc được chat id"
    return str(chat["id"]), None
