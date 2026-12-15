"""Web app local: lấy caption bài text/status của Page khác đã cào (giữ
nguyên, không xào) đăng lại Facebook dạng text thuần + nhờ Muse viết tiếp
caption thành bài dài hơn, đăng lên WordPress.

Chạy: py webapp.py, mở http://127.0.0.1:5250

API (JSON):
  GET/DELETE /api/posts          POST /api/posts/login | cookie | scan | stop
  GET/POST /api/posts/vias       PUT/DELETE /api/posts/vias/<id>
                                 POST /api/posts/vias/<id>/login | cookie
  GET/POST /api/bai-text         PUT/DELETE /api/bai-text/<id>
  POST /api/bai-text/<id>/approve | remake | retry
  POST /api/bai-text/retry-all
  POST /api/bai-text/topics {page_id, niche, n} -- AI tự nghĩ chủ đề & viết
  PUT  /api/bai-text/autopilot {enabled, page_id, niche, n, interval_hours}
  GET/POST /api/pages            PUT/DELETE /api/pages/<id>
  POST /api/pages/<id>/test-token | heal | resume
  GET  /api/pages/<id>/next-slot
  GET/POST /api/vias             PUT/DELETE /api/vias/<id>
  POST /api/vias/scan            POST /api/vias/import
  POST /api/wp/test
  GET/PUT /api/settings          GET/DELETE /api/logs
  GET  /api/worker               POST /api/worker/start | stop
  GET  /api/muse2api             POST /api/muse2api/start
  GET  /api/muse2api/addmuse     POST /api/muse2api/addmuse {content}
                                 POST /api/muse2api/museretry
  GET/DELETE /api/agent/messages POST /api/agent/chat {text}
  GET/PUT /api/agent/settings    POST /api/agent/settings/test
  GET/POST /api/pages/<id>/stats POST /api/pages/<id>/stats/analyze
  GET/PUT /api/telegram          POST /api/telegram/test | detect
"""

import json
import os
import re
import threading
import requests
import urllib.parse
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import bai_text
import fb_api
import fb_pages
import fb_posts
import agent_skills
import updater
import wp_image
import comment_cfg
import fb_token_tool
import gemini_agent
import muse2api_link
import paths
import slots
import telegram_notify
import via_pool
import webapp_db as db
import wp_api
from worker import WORKER

WEB_DIR = os.path.join(paths.APP_DIR, "web")
PORT_START = 5250      # khác các tool khác (5150 video mồi, 5050 đăng bài)
MAX_BODY = 1_000_000
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def valid(value, fmt):
    try:
        time.strptime(value, fmt)
        return True
    except (ValueError, TypeError):
        return False


def need_page(page_db_id):
    try:
        page = db.get_page(int(page_db_id))
    except (TypeError, ValueError):
        page = None
    if page is None:
        raise ApiError("không thấy Page — chọn Page", status=404)
    return page


def need_item(item_id):
    item = db.get_item(int(item_id))
    if item is None:
        raise ApiError("không thấy bài", status=404)
    return item


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    # ---------------- Trả lời ----------------

    def _send(self, body, content_type, status=200, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8", status)

    def _ok(self, **kw):
        self._json({"ok": True, **kw})

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.close_connection = True
            raise ApiError("dữ liệu gửi lên quá lớn", status=413)
        if length <= 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            raise ApiError("body không phải JSON hợp lệ")
        if not isinstance(data, dict):
            raise ApiError("body JSON phải là object")
        return data

    # ---------------- Chặn gọi từ nơi khác ----------------

    def _guard(self, method):
        """API chứa token Page và đăng được bài thật: chỉ nhận lời gọi từ
        chính trang của tool (chống trang web lạ và DNS rebinding)."""
        host = (self.headers.get("Host") or "").strip().lower()
        if urlparse(f"//{host}").hostname not in LOCAL_HOSTS:
            raise ApiError("Host không hợp lệ", status=403)
        if method == "GET":
            return      # trang khác không đọc được trả lời (không có CORS)
        site = self.headers.get("Sec-Fetch-Site")
        origin = (self.headers.get("Origin") or "").lower()
        if not (site in ("same-origin", "none") if site
                else origin == f"http://{host}"):
            raise ApiError("chỉ gọi được từ chính trang của tool", status=403)

    def _dispatch(self, method):
        try:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            if not path.startswith("/api/"):
                return self._static(method, path)
            data = {} if method == "GET" else self._body()
            self._guard(method)
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            self._api(method, path[4:], query, data)
        except ApiError as e:
            self._json({"ok": False, "error": e.message}, e.status)
        except ConnectionError:
            pass
        except Exception as e:  # noqa: BLE001 - trả lỗi gọn cho giao diện
            self._json({"ok": False, "error": f"lỗi server: {e}"}, 500)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _static(self, method, path):
        files = {"/": ("index.html", "text/html; charset=utf-8")}
        if method != "GET" or path not in files:
            self.close_connection = True
            raise ApiError("không có trang này", status=404)
        name, ctype = files[path]
        with open(os.path.join(WEB_DIR, name), "rb") as f:
            self._send(f.read(), ctype, extra=[("Cache-Control", "no-store")])

    def _api(self, method, path, query, data):
        routes = (
            (r"/bai-text/stats", self._bai_text_stats),
            (r"/bai-text/retry-all", self._bai_text_retry_all),
            (r"/bai-text/topics", self._bai_text_topics),
            (r"/bai-text/autopilot", self._bai_text_autopilot),
            (r"/bai-text(?:/(\d+)(?:/(approve|remake|retry))?)?", self._bai_text),
            (r"/posts/vias(?:/(\d+)(?:/(login|cookie))?)?", self._posts_vias),
            (r"/posts(?:/(login|cookie|scan|stop|logout))?", self._posts),
            (r"/pages/check-proxies", self._pages_check_proxies),
            (r"/pages/(\d+)/stats(?:/(analyze))?", self._page_stats),
            (r"/pages(?:/(\d+)(?:/(test-token|next-slot|heal|resume))?)?",
             self._pages),
            (r"/vias/scan", self._vias_scan),
            (r"/vias/import", self._vias_import),
            (r"/vias(?:/(\d+))?", self._vias),
            (r"/groups(?:/(\d+))?", self._groups),
            (r"/wp/sites(?:/(\d+))?", self._wp_sites),
            (r"/wp/images(?:/(\d+))?", self._wp_images),
            (r"/wp/comments(?:/(\d+)(?:/(translate))?)?", self._wp_comments),
            (r"/fbtool/(form|check|exchange-long|exchange-page)", self._fbtool),
            (r"/wp/test", self._wp_test),
            (r"/telegram(?:/(test|detect))?", self._telegram),
            (r"/agent/messages", self._agent_messages),
            (r"/agent/chat", self._agent_chat),
            (r"/agent/settings(?:/(test))?", self._agent_settings),
            (r"/update(?:/(check|apply))?", self._update),
            (r"/agent/skills", self._agent_skills),
            (r"/agent/commands/([^/]+)", self._agent_command),
            (r"/agent/schedules/(\d+)", self._agent_schedule),
            (r"/(settings|logs|worker)(?:/(start|stop))?", self._other),
            (r"/muse2api(?:/(start|addmuse|museretry))?", self._muse2api),
        )
        for pattern, handler in routes:
            m = re.fullmatch(pattern, path)
            if m:
                return handler(method, *m.groups(), query=query, data=data)
        raise ApiError("không có API này", status=404)

    # ---------------- Bài text (caption Reel -> FB text + WordPress) ----------------

    def _bai_text_stats(self, method, query, data):
        """Số liệu các bài đã đăng (lấy bằng token Page). POST = làm mới ngầm."""
        if method == "POST":
            return self._ok(started=fb_pages.refresh_item_stats(force=bool(data.get("force"))))
        if method != "GET":
            raise ApiError("method không hỗ trợ", status=405)
        return self._ok(stats=fb_pages.item_stats())

    def _bai_text_retry_all(self, method, query, data):
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        n = 0
        for item in db.list_bai_text():
            if item["status"] != db.STATUS_ERROR:
                continue
            bai_text.retry(item["id"])
            n += 1
        return self._ok(n=n)

    def _bai_text_topics(self, method, query, data):
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        niche = str(data.get("niche") or "").strip()
        try:
            n = int(data.get("n") or 5)
        except (TypeError, ValueError):
            n = 5
        page = need_page(data.get("page_id"))
        try:
            topics = bai_text.generate_topics(niche, n)
            ids = bai_text.add_from_topics(page["id"], topics)
        except ValueError as e:
            raise ApiError(str(e))
        db.set_settings({"ai_topic_niche": niche,
                         "ai_topic_batch_size": str(n)})
        db.add_log("info", f"Đã tạo {len(ids)} bài mới từ chủ đề AI cho Page"
                           f" {page['name']}.")
        return self._ok(n=len(ids), topics=topics)

    def _bai_text_autopilot(self, method, query, data):
        if method != "PUT":
            raise ApiError("method không hỗ trợ", status=405)
        enabled = bool(data.get("enabled"))
        page_id = str(data.get("page_id") or "").strip()
        niche = str(data.get("niche") or "").strip()
        try:
            n = max(1, min(30, int(data.get("n") or 5)))
        except (TypeError, ValueError):
            n = 5
        try:
            interval = max(0.1, float(data.get("interval_hours") or 24))
        except (TypeError, ValueError):
            raise ApiError("khoảng thời gian không hợp lệ")
        if enabled:
            need_page(page_id)
            if not niche:
                raise ApiError("chưa nhập lĩnh vực/định hướng")
        db.set_settings({"ai_autopilot_enabled": "1" if enabled else "0",
                         "ai_autopilot_page_id": page_id,
                         "ai_autopilot_interval_hours": str(interval),
                         "ai_topic_niche": niche, "ai_topic_batch_size": str(n)})
        db.add_log("info", f"Autopilot (AI tự nghĩ chủ đề): "
                           f"{'BẬT' if enabled else 'tắt'}.")
        return self._ok()

    def _bai_text(self, method, item_id, action, query, data):
        if item_id is None:
            if method == "GET":
                settings = db.get_all_settings()
                return self._ok(items=db.list_bai_text(), pages=db.list_pages(),
                                auto_approve=settings.get("bai_text_auto_approve") == "1",
                                ai_topic_niche=settings.get("ai_topic_niche") or "",
                                ai_topic_batch_size=settings.get("ai_topic_batch_size") or "5",
                                ai_autopilot_enabled=settings.get("ai_autopilot_enabled") == "1",
                                ai_autopilot_interval_hours=settings.get("ai_autopilot_interval_hours") or "24",
                                ai_autopilot_page_id=settings.get("ai_autopilot_page_id") or "")
            if method == "POST":
                return self._bai_text_add(data)
            if method == "PUT":
                db.set_settings({"bai_text_auto_approve":
                                 "1" if data.get("auto_approve") else "0"})
                return self._ok()
            raise ApiError("method không hỗ trợ", status=405)
        item = need_item(item_id)
        if action == "approve" and method == "POST":
            try:
                bai_text.approve(item["id"])
            except ValueError as e:
                raise ApiError(str(e))
            return self._ok(item=db.get_item(item["id"]), worker_running=WORKER.running)
        if action == "remake" and method == "POST":
            bai_text.remake(item["id"])
            return self._ok(item=db.get_item(item["id"]))
        if action == "retry" and method == "POST":
            if item["status"] != db.STATUS_ERROR:
                raise ApiError("chỉ chạy lại được bài bị lỗi")
            bai_text.retry(item["id"])
            return self._ok(item=db.get_item(item["id"]))
        if action is None and method == "DELETE":
            if query.get("fb") == "1" and item["fb_post_id"]:
                page = db.get_page(item["dest_page_id"])
                if page is not None:
                    self._delete_on_facebook(page, item["fb_post_id"])
            bai_text.delete(item["id"])
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    def _delete_on_facebook(self, page, post_id):
        proxies = fb_api.build_proxies(page["proxy"], page["protocol"])
        result, err = fb_api.fetch_page_token(
            page["token"], page["cookies"], proxies, page["page_id"])
        if not err:
            _ok, err = fb_api.delete_fb_object(post_id, result[0],
                                               page["cookies"], proxies)
        if err:
            raise ApiError(f"Chưa xoá được bài trên Facebook: {str(err)[:400]}",
                           status=502)

    def _bai_text_add(self, data):
        post_id = str(data.get("post_id") or "").strip()
        page_slug = str(data.get("page_slug") or "").strip()
        caption = str(data.get("caption") or "").strip()
        if not caption:
            raise ApiError("caption đang trống")
        if len(caption) > 20000:
            raise ApiError("caption quá dài")
        page = need_page(data.get("page_id"))
        try:
            new_id = bai_text.add(page["id"], post_id, page_slug, caption)
        except ValueError as e:
            raise ApiError(str(e))
        db.add_log("info", f"Đã thêm bài text #{new_id} cho Page {page['name']}.")
        self._ok(id=new_id)

    # ---------------- Cào bài Page ----------------

    def _posts(self, method, action, query, data):
        if action is None and method == "GET":
            return self._ok(items=fb_posts.list_posts(), job=fb_posts.status(),
                            proxy=db.get_all_settings()["scrape_proxy"],
                            hidden=db.get_all_settings()["scrape_headless"] == "1",
                            options={k: db.get_all_settings()[k] for k in (
                                "scrape_block_media", "scrape_trim_dom", "scrape_concurrent",
                                "scrape_use_main", "scrape_keepalive_hours")},
                            main={"logged": os.path.isdir(os.path.join(fb_posts.PROFILE_DIR, "Default")),
                                  "keepalive": fb_posts.keepalive_state().get(fb_posts.MAIN)},
                            vias=fb_posts.list_vias())
        if action is None and method == "DELETE":
            if fb_posts.status()["running"]:
                raise ApiError("đang cào — bấm Dừng trước khi xoá")
            fb_posts.clear(query.get("page") or None)
            return self._ok()
        if action == "stop" and method == "POST":
            fb_posts.stop()
            return self._ok()
        if action == "logout" and method == "POST":
            try:
                fb_posts.logout_main()
            except ValueError as e:
                raise ApiError(str(e))
            return self._ok()
        if action in ("login", "cookie", "scan") and method == "POST":
            return self._posts_start(action, data)
        raise ApiError("method không hỗ trợ", status=405)

    def _posts_start(self, action, data):
        proxy = str(data.get("proxy") or "").strip()[:300]
        try:
            fb_posts.playwright_proxy(proxy)
        except ValueError as e:
            raise ApiError(str(e))
        db.set_settings({"scrape_proxy": proxy})
        if action == "login":
            err = fb_posts.start_login(proxy)
        elif action == "cookie":
            try:
                err = fb_posts.start_import_cookie(str(data.get("cookie") or ""), proxy)
            except ValueError as e:
                raise ApiError(str(e))
        else:
            lines = [u.strip() for u in str(data.get("links") or "").splitlines()
                     if u.strip()]
            slugs = [fb_posts.page_slug(u) for u in lines]
            bad = [u for u, s in zip(lines, slugs) if not s]
            if bad:
                raise ApiError(f"không phải link Page Facebook: {bad[0][:120]}")
            if not slugs:
                raise ApiError("chưa dán link Page")
            if len(slugs) > fb_posts.MAX_PAGES:
                raise ApiError(f"tối đa {fb_posts.MAX_PAGES} Page một lần")
            try:
                count = int(data.get("max_posts") or 50)
            except (TypeError, ValueError):
                raise ApiError("số bài không hợp lệ")
            raw_vias = data.get("vias")
            via_ids = None
            if isinstance(raw_vias, list) and raw_vias:
                try:
                    via_ids = [int(v) for v in raw_vias]
                except (TypeError, ValueError):
                    raise ApiError("danh sách luồng không hợp lệ")
            try:
                err = fb_posts.start_scan(list(dict.fromkeys(slugs)),
                                       min(max(count, 1), fb_posts.MAX_POSTS),
                                       proxy, via_ids)
            except ValueError as e:
                raise ApiError(str(e))
        if err:
            raise ApiError(err, status=409)
        self._ok()

    def _posts_vias(self, method, via_id, action, query, data):
        if via_id is None:
            if method == "GET":
                return self._ok(vias=fb_posts.list_vias())
            if method == "POST":
                proxy = str(data.get("proxy") or "").strip()[:300]
                if proxy:
                    try:
                        fb_posts.playwright_proxy(proxy)
                    except ValueError as e:
                        raise ApiError(str(e))
                try:
                    new_id = fb_posts.add_via(str(data.get("name") or ""), proxy)
                except ValueError as e:
                    raise ApiError(str(e))
                return self._ok(id=new_id)
            raise ApiError("method không hỗ trợ", status=405)
        via = fb_posts.get_via(int(via_id))
        if via is None:
            raise ApiError("không thấy via", status=404)
        if action is None and method == "PUT":
            proxy = str(data.get("proxy", via["proxy"]) or "").strip()[:300]
            if proxy:
                try:
                    fb_posts.playwright_proxy(proxy)
                except ValueError as e:
                    raise ApiError(str(e))
            name = str(data.get("name", via["name"]) or "").strip() or via["name"]
            fb_posts.update_via(via["id"], name, proxy, data.get("enabled"))
            return self._ok()
        if action is None and method == "DELETE":
            if fb_posts.status()["running"]:
                raise ApiError("đang cào — bấm Dừng trước khi xoá via")
            fb_posts.delete_via(via["id"])
            return self._ok()
        if action in ("login", "cookie") and method == "POST":
            proxy = str(via["proxy"] or "").strip()[:300]      # via: trống = chạy thẳng
            try:
                fb_posts.playwright_proxy(proxy)
            except ValueError as e:
                raise ApiError(str(e))
            if action == "login":
                err = fb_posts.start_login(proxy, via_id=via["id"])
            else:
                try:
                    err = fb_posts.start_import_cookie(str(data.get("cookie") or ""),
                                                    proxy, via_id=via["id"])
                except ValueError as e:
                    raise ApiError(str(e))
            if err:
                raise ApiError(err, status=409)
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    # ---------------- Page ----------------

    def _pages(self, method, page_db_id, action, query, data):
        if page_db_id is None:
            if method == "GET":
                return self._ok(pages=db.list_pages())
            if method == "POST":
                return self._page_add(data)
            raise ApiError("method không hỗ trợ", status=405)
        page = need_page(page_db_id)
        if action == "next-slot" and method == "GET":
            found = slots.next_free_slot(page) or ("", "")
            return self._ok(date=found[0], time=found[1])
        if action == "test-token" and method == "POST":
            return self._test_token(page)
        if action == "heal" and method == "POST":
            return self._heal_page(page)
        if action == "resume" and method == "POST":
            db.resume_page(page["id"])
            db.add_log("info", f"[{page['name']}] Đã bỏ tạm dừng Page, hàng đợi chạy tiếp.")
            return self._ok(message="Đã bỏ tạm dừng.")
        if action is None and method == "PUT":
            self._check_preset(data)
            fb_id = str(data.get("page_id") or page["page_id"]).strip()
            if fb_id != page["page_id"] and db.get_page_by_fb_id(fb_id):
                raise ApiError("ID Page này đã thuộc Page khác")
            if not str(data.get("name", page["name"])).strip():
                raise ApiError("cần điền tên Page")
            db.update_page(page["id"], {**data, "page_id": fb_id})
            if "token" in data and str(data.get("token") or "").strip() != page["token"]:
                db.resume_page(page["id"])
                db.add_log("info", f"[{page['name']}] Đã cập nhật token mới, "
                                   f"bỏ tạm dừng Page.")
                return self._ok(resumed=True)
            return self._ok()
        if action is None and method == "DELETE":
            if WORKER.running:
                raise ApiError("bấm Dừng ở góc trên trước khi xoá Page")
            db.delete_page(page["id"])
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    def _heal_page(self, page):
        token, note = via_pool.heal(page, force=True)
        if not token:
            return self._ok(healed=False, note=note)
        db.update_page(page["id"], {"token": token})
        db.resume_page(page["id"])
        db.add_log("info", f"Đã lấy lại token Page {page['name']} "
                           f"(ID {page['page_id']}) từ {note}.")
        self._ok(healed=True, note=note)

    def _test_token(self, page):
        if not page["token"]:
            raise ApiError("Page này chưa có token")
        res = via_pool.via_health({"key": "", "label": page["name"],
                                   "token": page["token"], "cookies": page["cookies"],
                                   "proxy": page["proxy"], "protocol": page["protocol"]})
        db.add_log("info", f"[{page['name']}] Kiểm tra token: {res['state']}"
                           f" — {res.get('why') or ''}")
        self._ok(state=res["state"], why=res.get("why", ""), fix=res.get("fix", ""),
                 alive=res["state"] in ("OK", "PAGE_TOKEN"))

    def _pages_check_proxies(self, method, query, data):
        if method != "GET":
            raise ApiError("method không hỗ trợ", status=405)
        return self._ok(results=fb_api.check_page_proxies(db.list_pages()))

    @staticmethod
    def _check_preset(data):
        bad = slots.bad_preset_parts(data.get("slot_preset"))
        if bad:
            raise ApiError("khung giờ sai: " + ", ".join(bad) + " — viết dạng 03:00,09:00,15:00,21:00")

    def _page_add(self, data):
        self._check_preset(data)
        name = str(data.get("name") or "").strip()
        page_id = str(data.get("page_id") or "").strip()
        if not name:
            raise ApiError("cần điền tên Page")
        if not page_id:
            proxies = fb_api.build_proxies(data.get("proxy") or "",
                                           data.get("protocol") or "http")
            ok, found = fb_api.api_get(
                "/me/accounts", str(data.get("token") or ""),
                str(data.get("cookies") or ""), proxies,
                {"fields": "id,name", "limit": 100})
            matches = [p for p in found.get("data", [])
                       if p.get("name", "").casefold() == name.casefold()] if ok else []
            if len(matches) != 1:
                raise ApiError("không tìm được ID Page theo tên — điền ID Page")
            page_id = str(matches[0]["id"])
        if db.get_page_by_fb_id(page_id):
            raise ApiError(f"Page {page_id} đã có trong danh sách")
        self._ok(id=db.add_page({**data, "name": name, "page_id": page_id}))

    # ---------------- Via (quét tìm lại token Page) ----------------

    def _vias(self, method, via_id, query, data):
        if via_id is None:
            if method == "GET":
                return self._ok(
                    vias=db.list_vias(),
                    pool=[{"key": v["key"], "label": v["label"],
                           "proxy": v["proxy"]} for v in via_pool.pool()],
                    cache=db.cache_all())
            if method == "POST":
                return self._vias_add(data)
            raise ApiError("method không hỗ trợ", status=405)
        if db.get_via(via_id) is None:
            raise ApiError("không thấy via", status=404)
        if method == "PUT":
            db.update_via(via_id, data)
            return self._ok()
        if method == "DELETE":
            db.delete_via(via_id)
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    def _vias_add(self, data):
        raw = str(data.get("lines") or "").strip()
        added = 0
        if raw:
            for line in raw.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [p.strip() for p in line.split("|")]
                parts += [""] * (5 - len(parts))
                name, token, cookies, proxy, protocol = parts[:5]
                if not token:
                    continue
                db.add_via({"name": name, "token": token, "cookies": cookies,
                            "proxy": proxy, "protocol": protocol or "http"})
                added += 1
            if not added:
                raise ApiError("không có dòng nào có token")
        else:
            token = str(data.get("token") or "").strip()
            if not token:
                raise ApiError("cần dán token via")
            db.add_via({"name": str(data.get("name") or "").strip(),
                        "token": token,
                        "cookies": str(data.get("cookies") or "").strip(),
                        "proxy": str(data.get("proxy") or "").strip(),
                        "protocol": str(data.get("protocol") or "http").strip()})
            added = 1
        self._ok(added=added)

    def _vias_scan(self, method, query, data):
        if method == "GET":
            return self._ok(**via_pool.scan_status())
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        if not via_pool.start_scan():
            raise ApiError("đang quét rồi", status=409)
        return self._ok(started=True, total=len(via_pool.pool()))

    def _vias_import(self, method, query, data):
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        ids = data.get("ids") or []
        if not isinstance(ids, list) or not ids:
            raise ApiError("chọn Page cần thêm")
        pool = {v["key"]: v for v in via_pool.pool()}
        added, skipped = 0, []
        for pid in ids:
            pid = str(pid).strip()
            row = db.cache_get(pid)
            if not row or db.get_page_by_fb_id(pid):
                skipped.append(pid)
                continue
            via = pool.get(row.get("via_key") or "", {})
            db.add_page({"name": row.get("page_name") or pid,
                         "page_id": pid,
                         "token": row.get("page_token") or "",
                         "cookies": via.get("cookies", ""),
                         "proxy": via.get("proxy", ""),
                         "protocol": via.get("protocol", "http"),
                         "slot_preset": db.DEFAULT_PRESET})
            added += 1
        self._ok(added=added, skipped=skipped)

    # ---------------- WordPress ----------------

    def _fbtool(self, method, action, query, data):
        """Công cụ token Facebook (kiểm tra / đổi dài hạn / đổi token Page vĩnh viễn)."""
        keys = ("fbtool_token", "fbtool_app_id", "fbtool_app_secret", "fbtool_cookies", "fbtool_proxy")
        saved = db.get_all_settings()
        if action == "form":
            if method == "GET":
                form = {k: saved[k] for k in keys if k != "fbtool_app_secret"}
                return self._ok(form=form, has_secret=bool(saved["fbtool_app_secret"]))
            if method != "PUT":
                raise ApiError("method không hỗ trợ", status=405)
            new = {k: str(data.get(k) or "").strip() for k in keys}
            if not new["fbtool_app_secret"]:        # để trống = giữ secret đã lưu
                new.pop("fbtool_app_secret")
            if any(len(v) > 4000 for v in new.values()):
                raise ApiError("nội dung quá dài")
            db.set_settings(new)
            return self._ok()
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        token = fb_token_tool.clean_token(data.get("token"))
        if not token:
            raise ApiError("chưa dán token")
        app_id = str(data.get("app_id") or "").strip()
        app_secret = str(data.get("app_secret") or "").strip() or saved["fbtool_app_secret"]
        cookies = str(data.get("cookies") or "").strip()
        proxies = fb_api.build_proxies(str(data.get("proxy") or "").strip(), "http")
        try:
            if action == "check":
                return self._ok(**fb_token_tool.check(token, app_id, app_secret, cookies, proxies))
            if action == "exchange-long":
                new, expires, days = fb_token_tool.exchange_long(token, app_id, app_secret, cookies, proxies)
                return self._ok(long_token=new, expires=expires, days=days)
            pages = fb_token_tool.exchange_pages(token, app_id, app_secret, cookies, proxies)
        except fb_token_tool.ToolError as e:
            raise ApiError(str(e))
        have = {str(p["page_id"]): p["id"] for p in db.list_pages()}
        for p in pages:
            p["app_page_id"] = have.get(p["id"])
        db.add_log("info", f"Công cụ token FB: đổi token Page — {len(pages)} Page.")
        return self._ok(pages=pages)

    def _wp_comments(self, method, site_id, action, query, data):
        """Bình luận link / câu tương tác / chèn chữ cuối bài, riêng từng site (0 = mặc định)."""
        sites = [(0, db.wp_config()["url"] or "Site mặc định", db.get_all_settings()["wp_language"])] + [
            (s["id"], s["url"], s["language"]) for s in db.list_wp_sites()]
        if site_id is None:
            if method != "GET":
                raise ApiError("method không hỗ trợ", status=405)
            return self._ok(sites=[{"site_id": i, "label": label, "language": lang, "cfg": comment_cfg.get(i)}
                                   for i, label, lang in sites],
                            defaults={"link_pool": comment_cfg.DEFAULT_LINK_POOL,
                                      "bait_pool": comment_cfg.DEFAULT_BAIT_POOL})
        site_id = int(site_id)
        if site_id not in {s[0] for s in sites}:
            raise ApiError("không thấy site", status=404)
        try:
            if method == "PUT" and action is None:
                comment_cfg.save(site_id, data)
                return self._ok()
            if method == "POST" and action == "translate":
                return self._ok(pool=comment_cfg.translate(site_id, str(data.get("which") or "")))
        except ValueError as e:
            raise ApiError(str(e))
        raise ApiError("method không hỗ trợ", status=405)

    def _wp_images(self, method, site_id, query, data):
        """Ảnh đại diện WordPress của từng site (0 = site mặc định)."""
        if site_id is None:
            if method != "GET":
                raise ApiError("method không hỗ trợ", status=405)
            return self._ok(images=wp_image.listing())
        site_id = int(site_id)
        if site_id and site_id not in {s["id"] for s in db.list_wp_sites()}:
            raise ApiError("không thấy site", status=404)
        try:
            if method == "PUT":
                if data.get("image"):
                    wp_image.save(site_id, data["image"])
                if "enabled" in data:
                    wp_image.set_enabled(site_id, data["enabled"])
            elif method == "DELETE":
                wp_image.delete(site_id)
            else:
                raise ApiError("method không hỗ trợ", status=405)
        except ValueError as e:
            raise ApiError(str(e))
        return self._ok()

    def _wp_sites(self, method, site_id, query, data):
        if method == "GET" and site_id is None:
            return self._ok(sites=db.list_wp_sites())
        if method == "DELETE" and site_id:
            wp_image.delete(int(site_id))
            comment_cfg.delete(int(site_id))
            db.delete_wp_site(int(site_id))
            return self._ok()
        if (method, site_id is None) not in (("POST", True), ("PUT", False)):
            raise ApiError("method không hỗ trợ", status=405)
        if not re.match(r"^https?://", str(data.get("url") or "").strip()):
            raise ApiError("link site phải bắt đầu bằng http:// hoặc https://")
        if data.get("status") not in ("publish", "draft", "pending"):
            raise ApiError("trạng thái bài WordPress không hợp lệ")
        if len(str(data.get("language") or "")) > 60:
            raise ApiError("tên ngôn ngữ quá dài")
        self._ok(id=db.save_wp_site(data, int(site_id or 0)))

    def _groups(self, method, group_id, query, data):
        if method == "GET" and group_id is None:
            return self._ok(groups=db.list_groups())
        if method == "DELETE" and group_id:
            db.delete_group(int(group_id))
            return self._ok()
        if (method, group_id is None) not in (("POST", True), ("PUT", False)):
            raise ApiError("method không hỗ trợ", status=405)
        try:
            self._ok(id=db.save_group(data.get("name"), data.get("co_post"),
                                      int(group_id or 0)))
        except ValueError as e:
            raise ApiError(str(e))

    def _wp_test(self, method, query, data):
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        name, err = wp_api.test_connection(data)
        if err:
            raise ApiError(err, status=502)
        self._ok(name=name)

    # ---------------- Cài đặt, nhật ký, worker, muse2api ----------------

    def _other(self, method, name, action, query, data):
        if name == "settings" and action is None:
            if method == "GET":
                return self._ok(settings={**db.get_all_settings(), "fbtool_app_secret": ""})
            if method == "PUT":
                return self._settings_save(data)
        if name == "logs" and action is None:
            if method == "GET":
                return self._ok(logs=db.list_logs())
            if method == "DELETE":
                db.clear_logs()
                return self._ok()
        if name == "worker":
            if method == "GET" and action is None:
                return self._ok(worker=WORKER.status(), us_now=slots.now_info())
            if method == "POST" and action:
                ok, err = getattr(WORKER, action)()
                if not ok:
                    raise ApiError(err)
                return self._ok(worker=WORKER.status())
        raise ApiError("method không hỗ trợ", status=405)

    def _muse2api(self, method, action, query, data):
        if method == "GET" and action is None:
            return self._ok(muse2api=muse2api_link.status())
        if method == "POST" and action == "start":
            err = muse2api_link.ensure_running(wait=0)
            return self._ok(muse2api=muse2api_link.status(), start_error=err)
        if method == "GET" and action == "addmuse":
            return self._ok(job=muse2api_link.addmuse_status())
        if method == "POST" and action == "addmuse":
            content = str(data.get("content") or "")
            if len(content) > 200_000:
                raise ApiError("file quá lớn (tối đa 200KB)")
            err = muse2api_link.start_addmuse(content, bool(data.get("hidden")))
            if err:
                raise ApiError(err)
            return self._ok(job=muse2api_link.addmuse_status())
        if method == "POST" and action == "museretry":
            err = muse2api_link.start_relogin_failed(bool(data.get("hidden")))
            if err:
                raise ApiError(err)
            return self._ok(job=muse2api_link.addmuse_status())
        raise ApiError("method không hỗ trợ", status=405)

    # ---------------- Số liệu Page, AI Agent ----------------

    def _page_stats(self, method, page_db_id, action, query, data):
        page = need_page(page_db_id)
        try:
            if method == "GET" and action is None:
                return self._ok(**fb_pages.get_stats(page["id"]))
            if method == "POST" and action is None:
                return self._ok(started=fb_pages.start_refresh(page))
            if method == "POST":
                return self._ok(text=gemini_agent.analyze_page(page))
        except (ValueError, RuntimeError, OSError) as e:
            raise ApiError(str(e), status=502)
        raise ApiError("method không hỗ trợ", status=405)

    def _agent_messages(self, method, query, data):
        if method == "GET":
            return self._ok(messages=db.list_agent_messages())
        if method == "DELETE":
            db.clear_agent_messages()
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    def _agent_chat(self, method, query, data):
        text = str(data.get("text") or "").strip()
        if method != "POST":
            raise ApiError("method không hỗ trợ", status=405)
        if not text or len(text) > 8000:
            raise ApiError("tin nhắn trống hoặc quá dài")
        try:
            return self._ok(reply=gemini_agent.run_agent(text))
        except ValueError as e:
            raise ApiError(str(e))

    def _agent_settings(self, method, action, query, data):
        s = db.get_all_settings()
        if method == "GET" and action is None:
            return self._ok(has_key=bool(s["gemini_api_key"]), model=s["gemini_model"],
                            enabled=s["gemini_agent_enabled"] == "1",
                            interval_hours=s["gemini_agent_interval_hours"],
                            memory=gemini_agent.read_memory())
        key = str(data.get("api_key") or "").strip() or s["gemini_api_key"]
        model = str(data.get("model") or "").strip() or db.DEFAULTS["gemini_model"]
        if not re.fullmatch(r"[\w.\-]{1,80}", model):
            raise ApiError("tên model không hợp lệ")
        if method == "POST" and action == "test":
            if not key:
                raise ApiError("chưa nhập Gemini API key")
            err = gemini_agent.test_connection(key, model)
            if err:
                raise ApiError(err, status=502)
            return self._ok()
        if method == "PUT" and action is None:
            enabled = bool(data.get("enabled"))
            if enabled and not key:
                raise ApiError("cần Gemini API key để bật tự chạy")
            try:
                interval = float(data.get("interval_hours") or 6)
                if not 0.5 <= interval <= 999:
                    raise ValueError
            except (TypeError, ValueError):
                raise ApiError("khoảng cách giờ phải từ 0.5 đến 999")
            if "memory" in data:
                try:
                    gemini_agent.write_memory(data["memory"])
                except ValueError as e:
                    raise ApiError(str(e))
            db.set_settings({"gemini_api_key": key, "gemini_model": model,
                             "gemini_agent_enabled": "1" if enabled else "0",
                             "gemini_agent_interval_hours": f"{interval:g}"})
            return self._ok()
        raise ApiError("method không hỗ trợ", status=405)

    def _update(self, method, action, query, data):
        if action is None and method == "GET":
            return self._ok(update=updater.status())
        if action == "check" and method == "POST":
            return self._ok(update=updater.check(force=True))
        if action == "apply" and method == "POST":
            try:
                changed = updater.apply()
            except (ValueError, OSError, requests.RequestException) as e:
                raise ApiError(f"cập nhật lỗi: {e}")
            if changed:
                open(paths.data_path(".restarted"), "w").close()
                updater.restart_soon(lambda: WORKER.status()["current"] is not None)
            return self._ok(changed=changed, restarting=bool(changed))
        raise ApiError("method không hỗ trợ", status=405)

    def _agent_skills(self, method, query, data):
        if method != "GET":
            raise ApiError("method không hỗ trợ", status=405)
        return self._ok(commands=agent_skills.list_commands(),
                        schedules=agent_skills.list_schedules(),
                        tools=[{"name": name, "description": tool[1]}
                               for name, tool in gemini_agent.TOOLS.items()])

    def _agent_command(self, method, name, query, data):
        """Sửa hoặc xoá 1 lệnh đã học."""
        name = urllib.parse.unquote(name)
        try:
            if method == "PUT":
                agent_skills.save_command(name, data.get("description"), data.get("steps"))
            elif method == "DELETE":
                agent_skills.delete_command(name)
            else:
                raise ApiError("method không hỗ trợ", status=405)
        except ValueError as e:
            raise ApiError(str(e))
        return self._ok()

    def _agent_schedule(self, method, schedule_id, query, data):
        try:
            if method == "PUT":
                agent_skills.set_enabled(schedule_id, bool(data.get("enabled")))
            elif method == "DELETE":
                agent_skills.delete_schedule(schedule_id)
            else:
                raise ApiError("method không hỗ trợ", status=405)
        except ValueError as e:
            raise ApiError(str(e))
        return self._ok()

    # ---------------- Telegram ----------------

    def _telegram(self, method, action, query, data):
        if action is None:
            if method == "GET":
                s = db.get_all_settings()
                return self._ok(enabled=s.get("tg_enabled") == "1",
                                bot_token=s.get("tg_bot_token") or "",
                                chat_id=s.get("tg_chat_id") or "")
            if method == "PUT":
                token = str(data.get("bot_token") or "").strip()[:200]
                chat_id = str(data.get("chat_id") or "").strip()[:64]
                enabled = bool(data.get("enabled"))
                if enabled and not (token and chat_id):
                    raise ApiError("cần đủ Bot Token và Chat ID để bật")
                db.set_settings({"tg_enabled": "1" if enabled else "0",
                                 "tg_bot_token": token, "tg_chat_id": chat_id})
                return self._ok()
            raise ApiError("method không hỗ trợ", status=405)
        if action == "test" and method == "POST":
            token = str(data.get("bot_token") or "").strip()
            chat_id = str(data.get("chat_id") or "").strip()
            if not (token and chat_id):
                raise ApiError("cần đủ Bot Token và Chat ID")
            err = telegram_notify.test_send(token, chat_id)
            if err:
                raise ApiError(f"gửi thử lỗi: {err}"[:400], status=502)
            return self._ok()
        if action == "detect" and method == "POST":
            token = str(data.get("bot_token") or "").strip()
            if not token:
                raise ApiError("chưa nhập Bot Token")
            chat_id, err = telegram_notify.find_chat_id(token)
            if err:
                raise ApiError(err)
            return self._ok(chat_id=chat_id)
        raise ApiError("method không hỗ trợ", status=405)

    def _settings_save(self, data):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        zone = str(data.get("us_tz") or "").strip()
        if zone:
            try:
                ZoneInfo(zone)
            except (ZoneInfoNotFoundError, ValueError):
                raise ApiError(f"không đọc được múi giờ '{zone}'")
        jitter = str(data.get("slot_jitter_minutes") or "").strip()
        if jitter and not (jitter.isdigit() and int(jitter) <= 120):
            raise ApiError("số phút random phải từ 0 đến 120")
        batch_size = str(data.get("bai_text_batch_size") or "").strip()
        if batch_size and not (batch_size.isdigit() and 1 <= int(batch_size) <= 20):
            raise ApiError("số bài gửi Muse mỗi đợt phải từ 1 đến 20")
        cooldown = str(data.get("bai_text_batch_cooldown_seconds") or "").strip()
        if cooldown and not (cooldown.isdigit() and int(cooldown) <= 3600):
            raise ApiError("thời gian nghỉ giữa đợt phải từ 0 đến 3600 giây")
        conc = str(data.get("scrape_concurrent") or "").strip()
        if conc and not (conc.isdigit() and 1 <= int(conc) <= fb_posts.MAX_CONCURRENCY):
            raise ApiError(f"số Page cào cùng lúc phải từ 1 đến {fb_posts.MAX_CONCURRENCY}")
        hours = str(data.get("scrape_keepalive_hours") or "").strip()
        if hours:
            try:
                if not 0 <= float(hours) <= 720:
                    raise ValueError
            except ValueError:
                raise ApiError("giờ gia hạn phiên phải từ 0 đến 720")
        if len(str(data.get("wp_caption_prompt") or "")) > 2000:
            raise ApiError("prompt caption tối đa 2000 ký tự")
        if len(str(data.get("wp_write_prompt") or "")) > 4000:
            raise ApiError("prompt tối đa 4000 ký tự")
        wp_status = str(data.get("wp_status") or "").strip()
        if wp_status and wp_status not in ("publish", "draft", "pending"):
            raise ApiError("trạng thái bài WordPress không hợp lệ")
        if len(str(data.get("wp_url") or "")) > 300:
            raise ApiError("link site WordPress quá dài")
        db.set_settings(data)
        self._ok()


_instance_lock = None


def _lock_instance():
    """Mỗi thư mục data chỉ 1 tool chạy, kẻo 2 tool đăng trùng bài."""
    global _instance_lock
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    f = open(paths.data_path("webapp.lock"), "a+b")
    try:
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    _instance_lock = f
    return True


def _open_browser(url):
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def main():
    if not _lock_instance():
        try:
            with open(paths.data_path("webapp.url"), encoding="ascii") as f:
                url = f.read().strip()
        except OSError:
            url = f"http://127.0.0.1:{PORT_START}"
        print(f"Tool đang chạy sẵn, chỉ mở lại trang: {url}")
        return _open_browser(url)
    db.init_db()
    fb_posts.init()
    fb_pages.init()
    agent_skills.init()
    comment_cfg.init()
    server = None
    port = PORT_START
    for port in range(PORT_START, PORT_START + 10):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        print(f"Không mở được cổng {PORT_START}-{PORT_START + 9}.")
        raise SystemExit(1)
    url = f"http://127.0.0.1:{port}"
    with open(paths.data_path("webapp.url"), "w", encoding="ascii") as f:
        f.write(url)
    print(f"Tool Bài text + WordPress đã chạy: {url}")
    print("Giữ cửa sổ này mở. Bấm Ctrl+C để tắt.")
    threading.Thread(target=muse2api_link.ensure_running, daemon=True).start()
    bai_text.start()
    gemini_agent.start()
    threading.Thread(target=fb_posts.keepalive_loop, args=(threading.Event(),), daemon=True,
                     name="fb-keepalive").start()
    threading.Thread(target=updater.auto_check_loop, args=(threading.Event(),), daemon=True,
                     name="update-check").start()
    if db.get_all_settings()["worker_autostart"] == "1":
        WORKER.start()
    restarted = paths.data_path(".restarted")
    if os.path.exists(restarted):       # vừa tự cập nhật: tab cũ sẽ tự nạp lại
        os.remove(restarted)
    else:
        _open_browser(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng.")


if __name__ == "__main__":
    main()
