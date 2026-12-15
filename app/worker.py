"""Luồng đăng bài: lấy bài đã đăng WordPress + đã xếp giờ trong bai_text,
đăng text thuần (caption giữ nguyên) lên Facebook Page (hẹn giờ hoặc đăng
ngay). Bài đã sang 'đã hẹn' thì Facebook giữ lịch, máy không cần mở tới
giờ đăng."""

import threading
import time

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
        """Bài đã lên Facebook thì Page tự bình luận link bài WordPress."""
        if time.time() < self._link_check_at:
            return
        self._link_check_at = time.time() + 60
        s = db.get_all_settings()
        if s["wp_link_comment_enabled"] != "1":
            return
        for item in db.items_need_link_comment():
            page = db.get_page(item["dest_page_id"])
            # Bài nháp trên WordPress thì người ngoài không mở được link.
            if not page or db.wp_config(page)["status"] != "publish":
                continue
            prefix = f"[#{item['id']} · {page['name']}]"
            try:
                fb_pages.comment(page, item["fb_post_id"], s["wp_link_comment_text"]
                                 .replace("{link}", item["wp_post_url"]))
            except ValueError as e:
                db.update_item(item["id"], link_tries=item["link_tries"] + 1)
                db.add_log("warn", f"{prefix} bình luận link lỗi: {e}")
                continue
            db.update_item(item["id"], link_done=1)
            db.add_log("info", f"{prefix} Đã bình luận link WordPress.")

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
        post_id, err = fb_api.create_fb_text_post(
            page["page_id"], result[0], item["caption"], scheduled_ts,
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
                    page["page_id"], token, item["caption"], scheduled_ts,
                    page["cookies"], proxies)
                result = (token, page["name"])
            if err and fb_api.is_auth_error(err):
                info = fb_api.classify_token_error(err)
                if info["state"] not in ("NETWORK", "RATE_LIMIT", "UNKNOWN"):
                    raise AuthPaused(f"{info['why']} · {note}", info.get("fix") or "")
        if err:
            hint = fb_api.describe_error(err)
            return f"Lỗi đăng Facebook: {err}" + (f" — {hint}" if hint else "")
        db.update_item(item["id"], status=db.STATUS_POSTED, fb_post_id=post_id,
                       fb_link=fb_api.fb_post_link(page["page_id"], post_id, video=False),
                       error="")
        db.add_log("info", f"{prefix} Đã {'hẹn giờ' if scheduled_ts else 'đăng'}: {post_id}.")
        return None


WORKER = Worker()
