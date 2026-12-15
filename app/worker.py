"""Luồng đăng bài: lấy bài đã đăng WordPress + đã xếp giờ trong bai_text,
đăng text thuần (caption giữ nguyên) lên Facebook Page (hẹn giờ hoặc đăng
ngay). Bài đã sang 'đã hẹn' thì Facebook giữ lịch, máy không cần mở tới
giờ đăng."""

import random
import threading
import time

import comment_cfg
import fb_api
import fb_pages
import slots
import telegram_notify
import via_pool
import webapp_db as db

# Token Page chết thì TẠM DỪNG Page và thử lại sau chừng này giây, KHÔNG
# đánh lỗi hàng loạt bài đang chờ.
HEAL_GAP = 600


class AuthPaused(Exception):
    """Token Page chết -> dừng Page, giữ nguyên bài chờ đăng."""

    def __init__(self, why, fix=""):
        super().__init__(why)
        self.why, self.fix = why, fix


class Worker:
    def __init__(self):
        self._thread = None
        self._stop = threading.Event()
        self._current = None
        self._link_check_at = 0

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def status(self):
        return {"running": self.running,
                "stopping": self.running and self._stop.is_set(),
                "current": self._current}

    def start(self):
        if self.running:
            return False, "đang chạy rồi"
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="worker")
        self._thread.start()
        db.add_log("info", "Phần đăng Facebook đã chạy.")
        return True, None

    def stop(self):
        if not self.running:
            return False, "không chạy"
        self._stop.set()
        db.add_log("info", "Đang dừng (bài đang đẩy sẽ chạy nốt)...")
        return True, None

    def _loop(self):
        while not self._stop.is_set():
            try:
                self._comment_links()
                item = db.next_queued()
                if item is None:
                    self._stop.wait(5)
                    continue
                self.process(item)
            except Exception as e:  # noqa: BLE001 - luồng không được chết
                db.add_log("error", f"Lỗi vòng đăng bài: {e}")
                self._stop.wait(30)

    def _comment_links(self):
        """Bài đã lên Facebook: comment câu tương tác sau N giây, comment link WordPress
        theo giờ hẹn (hoặc sớm hơn nếu bài có tương tác). Cài đặt riêng theo site của Page."""
        if time.time() < self._link_check_at:
            return
        self._link_check_at = time.time() + 20
        now, stats_left = int(time.time()), 15
        for item in db.items_need_comments():
            page = db.get_page(item["dest_page_id"])
            if not page:
                continue
            cfg = comment_cfg.for_page(page)
            pub = item["fb_live_ts"] or item["updated_at"]
            prefix = f"[#{item['id']} · {page['name']}]"
            if cfg["bait_on"] and not item["bait_done"] and now >= pub + cfg["bait_delay"]:
                self._bait(item, page, cfg, prefix)
            if not cfg["link_on"] or item["link_done"] or not item["wp_post_url"]:
                continue
            # Bài nháp trên WordPress thì người ngoài không mở được link.
            if db.wp_config(page)["status"] != "publish":
                continue
            if cfg["smart_on"]:        # gắn sớm: số phút lớn nhất là hạn chậm nhất
                due = pub + cfg["link_max"] * 60
            else:
                due = item["link_due_ts"] or pub + 120
            reason = "đến giờ hẹn" if now >= due else ""
            if not reason and cfg["smart_on"] and stats_left > 0:
                gap = cfg["smart_check"] * 60
                if now >= pub + gap and now - item["link_checked_ts"] >= gap:
                    stats_left -= 1
                    db.update_item(item["id"], link_checked_ts=now)
                    reason = self._engaged(item, page, cfg, prefix)
            if reason:
                self._link(item, page, cfg, prefix, reason)

    def _engaged(self, item, page, cfg, prefix):
        try:
            st = fb_pages.fetch_post_stats(page, item["fb_post_id"])
        except Exception as e:  # noqa: BLE001 - token chết, bài chưa lên...: để lần sau
            db.add_log("warn", f"{prefix} không xem được tương tác: {fb_pages.clean_error(e)[:150]}")
            return ""
        likes, comments = st.get("reactions") or 0, st.get("comments") or 0
        if item["bait_done"] == 1:      # không tính câu tương tác do chính Page đã comment
            comments = max(0, comments - 1)
        liked = cfg["smart_likes"] > 0 and likes >= cfg["smart_likes"]
        talked = cfg["smart_comments"] > 0 and comments >= cfg["smart_comments"]
        if liked or talked:
            return f"bài có tương tác ({likes} cảm xúc, {comments} bình luận)"
        return ""

    def _bait(self, item, page, cfg, prefix):
        try:
            fb_pages.comment(page, item["fb_post_id"], random.choice(cfg["bait_pool"]))
        except ValueError as e:
            db.update_item(item["id"], bait_done=2)
            db.add_log("warn", f"{prefix} comment câu tương tác lỗi: {e}")
            return
        db.update_item(item["id"], bait_done=1)
        db.add_log("info", f"{prefix} Đã comment câu tương tác.")

    def _link(self, item, page, cfg, prefix, reason):
        try:
            fb_pages.comment(page, item["fb_post_id"],
                             random.choice(cfg["link_pool"]).replace("{link}", item["wp_post_url"]))
        except ValueError as e:
            db.update_item(item["id"], link_tries=item["link_tries"] + 1)
            db.add_log("warn", f"{prefix} bình luận link lỗi: {e}")
            return
        db.update_item(item["id"], link_done=1)
        db.add_log("info", f"{prefix} Đã bình luận link WordPress ({reason}).")

    def process(self, item):
        page = db.get_page(item["dest_page_id"])
        prefix = f"[#{item['id']} · {page['name'] if page else '?'}]"
        self._current = {"id": item["id"], "stage": "Đang đăng bài text lên Facebook"}
        error, paused = None, None
        try:
            error = "Page đã bị xoá" if page is None else self._post(item, page, prefix)
        except AuthPaused as e:
            paused = e
        except Exception as e:  # noqa: BLE001
            error = f"Lỗi không ngờ: {e}"
        finally:
            self._current = None
        if paused is not None:
            self._pause(item, page, prefix, paused.why, paused.fix)
            return
        if error:
            db.update_item(item["id"], status=db.STATUS_ERROR, error=error[:600])
            db.add_log("error", f"{prefix} {error}")
            telegram_notify.notify(f"❌ {prefix} {error}"[:500])

    def _pause(self, item, page, prefix, why, fix=""):
        """Token chết: Page tạm dừng, bài trả về 'queued' (giữ nguyên), hẹn
        giờ tự thử lại."""
        db.set_token_state(page["id"], "dead", why,
                           next_heal=int(time.time()) + HEAL_GAP, bump_tries=True)
        db.update_item(item["id"], status=db.STATUS_QUEUED, error="")
        db.add_log("warn", f"{prefix} TẠM DỪNG Page — token chết: {why}. "
                           f"Bài giữ nguyên, tự thử lại sau {HEAL_GAP // 60} phút.")
        msg = f"⏸ {prefix} token Page tạm chết — đã TẠM DỪNG Page này.\nLý do: {why}"
        if fix:
            msg += f"\nCách xử lý: {fix}"
        telegram_notify.notify(msg[:900])

    def _resolve_token(self, page, prefix, proxies):
        """Lấy token Page dùng được: token trong Page -> nếu chết thì quét
        via (khớp theo ID Page) để lấy token mới và lưu lại."""
        result, err = fb_api.fetch_page_token(
            page["token"], page["cookies"], proxies, page["page_id"])
        if not err:
            return result, None
        db.add_log("warn", f"{prefix} Token Page không dùng được: {str(err)[:200]}")
        token, note = via_pool.heal(page)
        if not token:
            info = fb_api.classify_token_error(str(err))
            if info["state"] in ("NETWORK", "RATE_LIMIT", "UNKNOWN"):
                return None, (f"{err} — {note} (đã quét via, khớp theo ID Page"
                              f" {page['page_id']})")
            raise AuthPaused(f"{info['why']} · {note}", info.get("fix") or "")
        db.update_page(page["id"], {"token": token})
        db.add_log("info", f"{prefix} Đã lấy lại token Page từ {note} "
                           f"(khớp ID Page {page['page_id']}).")
        return (token, page["name"]), None

    def _post(self, item, page, prefix):
        """Trả về lỗi (str) hoặc None."""
        proxies = fb_api.build_proxies(page["proxy"], page["protocol"])
        result, err = self._resolve_token(page, prefix, proxies)
        if err:
            return f"Không lấy được Page token: {err}"
        # Mốc vừa qua do hàng đợi tắc: dời sang khung trống, không đăng dồn.
        now = int(time.time())
        slot_ts = item["slot_ts"]
        if item["slot_date"] and 0 < slot_ts <= now <= slot_ts + slots.SLOT_GRACE_SECONDS:
            moved = slots.move_to_next_free_slot(item, page)
            if moved:
                db.add_log("warn", f"{prefix} giờ đăng đã qua — dời sang {moved[1]} {moved[0]}.")
                item = db.get_item(item["id"])
        scheduled_ts, err, note = slots.resolve(item)
        if err:
            return err
        if note:
            db.add_log("warn", f"{prefix} {note}.")
        db.add_log("info", f"{prefix} Đang đăng bài text...")
        cfg = comment_cfg.for_page(page)
        message = item["caption"]
        if cfg["extra_on"] and cfg["extra_text"]:        # chèn thêm chữ cuối bài Facebook
            message = message.rstrip() + "\n\n" + cfg["extra_text"]
        post_id, err = fb_api.create_fb_text_post(
            page["page_id"], result[0], message, scheduled_ts,
            page["cookies"], proxies)
        if err and fb_api.is_auth_error(err):
            # Token vừa bị Facebook từ chối giữa đường: quét lại via, khớp
            # theo ID Page, rồi đẩy lại đúng bài này bằng token mới.
            token, note = via_pool.heal(page, force=True)
            if token and token != result[0]:
                db.update_page(page["id"], {"token": token})
                db.add_log("warn", f"{prefix} Token bị từ chối — thử lại bằng "
                                   f"token lấy từ {note} (khớp ID Page).")
                post_id, err = fb_api.create_fb_text_post(
                    page["page_id"], token, message, scheduled_ts,
                    page["cookies"], proxies)
                result = (token, page["name"])
            if err and fb_api.is_auth_error(err):
                info = fb_api.classify_token_error(err)
                if info["state"] not in ("NETWORK", "RATE_LIMIT", "UNKNOWN"):
                    raise AuthPaused(f"{info['why']} · {note}", info.get("fix") or "")
        if err:
            hint = fb_api.describe_error(err)
            return f"Lỗi đăng Facebook: {err}" + (f" — {hint}" if hint else "")
        live_ts = scheduled_ts or int(time.time())
        delay = random.randint(cfg["link_min"], max(cfg["link_min"], cfg["link_max"]))
        db.update_item(item["id"], status=db.STATUS_POSTED, fb_post_id=post_id,
                       link_due_ts=live_ts + delay * 60, fb_live_ts=live_ts,
                       fb_link=fb_api.fb_post_link(page["page_id"], post_id, video=False),
                       error="")
        db.add_log("info", f"{prefix} Đã {'hẹn giờ' if scheduled_ts else 'đăng'}: {post_id}.")
        return None


WORKER = Worker()
