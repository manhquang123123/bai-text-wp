#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tự đăng nhập hàng loạt các acc Muse mua từ accgiare (email + hòm thư đọc OTP
công khai) rồi xuất cookie thẳng vào muse2api. Không cần mật khẩu — Muse chỉ
hỏi email rồi gửi mã 6 số, trang accgiare lộ sẵn mã đó qua 1 API JSON công khai.

Input: file text mỗi dòng  email|link_hom_thu  (đúng định dạng file accgiare
hay gửi kèm đơn hàng, kiểu "ACCGIARE_..._5acc.txt").

Dùng:
    venv\\Scripts\\python tools\\accgiare_auto_login.py danh_sach.txt
    (tuỳ chọn) --label-prefix accgiare-   thêm tiền tố vào nhãn lưu trong muse2api
               --proxy-from 10            gắn proxy giống acc nhãn "10" đã có
               --delay 8                  nghỉ giữa 2 acc (giây), mặc định 5
               --keep-open                không tự đóng cửa sổ Chrome (debug)

An toàn:
  - Acc nào trang Muse đòi captcha / báo "hoạt động bất thường" / chặn thì
    BỎ QUA LUÔN, không thử giải hay né — in ra để bạn tự xử lý acc đó.
  - Không ghi mã OTP hay nội dung email ra file nào, chỉ in ra màn hình lúc
    chạy. Acc nào đã có trong muse2api (trùng nhãn = email) thì bỏ qua, chạy
    lại thoải mái không bị nhập trùng.
"""
import argparse
import base64
import json
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import layout  # noqa: E402
import proxy as proxymod  # noqa: E402 — relay cục bộ để Chrome đi qua proxy có mật khẩu

SITE = "https://muse.ai/"
ESSENTIAL = "hatch_sess"
# Proxy chập chờn hay làm trang treo/kẹt giữa chừng (không hẳn lỗi acc) — chỗ nào
# bị treo thì F5 rồi làm lại bước đó, chờ 10s sau mỗi F5, tối đa 3 lần F5/1 chỗ.
MAX_STUCK_RELOADS = 3
STUCK_RELOAD_WAIT = 10


def _free_port():
    """Cổng debug Chrome: để hệ điều hành tự cấp cổng trống, KHÔNG dùng số cố
    định — 1 tiến trình script cũ còn sót (crash/chưa thoát hẳn) mà dùng
    chung 1 cổng cố định thì 2 Chrome đá cổng nhau, lệnh CDP bị nối nhầm sang
    Chrome của tiến trình kia, kẹt/lỗi khó hiểu."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def env(key, default=""):
    try:
        for line in open(layout.env_path(ROOT), encoding="utf-8-sig"):
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return default


M2A = f"http://127.0.0.1:{layout._env_port(ROOT)}"
M2A_KEY = env("MUSE2API_KEY")
# Nhớ lại email + link hòm thư gốc của từng acc đã nhập (để acc nào sau này bị
# đăng xuất/lỗi thì tool tự đăng nhập lại được, không cần người gửi lại file) —
# để trong data/ theo quy ước dữ liệu nhạy cảm của dự án, không đưa lên git.
SOURCES_PATH = os.path.join(layout.data_dir(ROOT), "accgiare_sources.json")
# accgiare chặn thẳng request không có User-Agent (403) — mail.tm cũ không cần
# nhưng trang này thì bắt buộc phải giả User-Agent trình duyệt thật.
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
       " (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}


def say(msg=""):
    try:
        print(time.strftime("%H:%M:%S ") + msg, flush=True)
    except UnicodeEncodeError:
        print((time.strftime("%H:%M:%S ") + msg).encode("utf-8", "replace").decode("utf-8", "replace"), flush=True)


def m2a_http(method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        M2A + path, data=data, method=method,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {M2A_KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except ValueError:
            return e.code, {"detail": txt[:300]}


class CaptchaBlocked(RuntimeError):
    pass


class LoginFailed(RuntimeError):
    pass


# ---------------------------------------------------------------- WebSocket tối giản (không cần cài gì)
class WS:
    def __init__(self, url, timeout=15.0):
        assert url.startswith("ws://"), url
        rest = url[5:]
        hostport, _, path = rest.partition("/")
        path = "/" + path
        host, _, port = hostport.partition(":")
        port = int(port or 80)
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("WebSocket bắt tay bị ngắt")
            buf += chunk
        if b" 101" not in buf.split(b"\r\n", 1)[0]:
            raise ConnectionError("WebSocket bắt tay thất bại")
        self._id = 0

    def _frame(self, opcode, payload):
        head = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(head) + masked)

    def send_text(self, text):
        self._frame(0x1, text.encode("utf-8"))

    def _read(self, n):
        out = b""
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("mất kết nối")
            out += chunk
        return out

    def recv_text(self):
        while True:
            h = self._read(2)
            opcode = h[0] & 0x0F
            masked = h[1] & 0x80
            ln = h[1] & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read(8))[0]
            mk = self._read(4) if masked else None
            data = self._read(ln) if ln else b""
            if mk:
                data = bytes(b ^ mk[i % 4] for i, b in enumerate(data))
            if opcode == 0x1:
                return data.decode("utf-8", "replace")
            if opcode == 0x9:
                self._frame(0xA, data)
            elif opcode == 0x8:
                raise ConnectionError("server đóng kết nối")

    def call(self, method, params=None, timeout=20.0):
        self._id += 1
        mid = self._id
        self.send_text(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                msg = json.loads(self.recv_text())
            except socket.timeout:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(f"CDP {method} quá hạn")

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def find_chrome():
    if sys.platform == "win32":
        roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 os.environ.get("LOCALAPPDATA"), r"C:\Program Files", r"C:\Program Files (x86)"]
        rel = (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")
        cands = [os.path.join(r, p) for r in roots if r for p in rel]
    elif sys.platform == "darwin":
        cands = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    else:
        cands = ["google-chrome", "google-chrome-stable", "chromium", "microsoft-edge"]
    for c in cands:
        if os.path.isfile(c):
            return c
        if not os.path.isabs(c) and shutil.which(c):
            return shutil.which(c)
    return None


def wait_cdp_targets(port, timeout=30.0):
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/json"
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                return json.load(r)
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.5)
    raise RuntimeError(f"Chrome chưa mở xong cổng debug ({port}): {last}")


class Page:
    def __init__(self, port):
        self.port = port
        targets = wait_cdp_targets(port)
        t = next((x for x in targets if x["type"] == "page" and "muse.ai" in x.get("url", "")), None)
        if not t:
            t = next((x for x in targets if x["type"] == "page"), targets[0])
        self.ws_url = t["webSocketDebuggerUrl"]
        self.ws = WS(self.ws_url)

    def call(self, method, **params):
        return self.ws.call(method, params)

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            return None
        return r.get("result", {}).get("value")

    def click_text(self, pattern):
        """Bấm (chuột thật) vào nút/link đang HIỆN trong màn hình, khớp regex `pattern`."""
        pos = self.js(
            "(()=>{const re=" + json.dumps(pattern) + ";"
            "const els=[...document.querySelectorAll('a,button,[role=button],[type=submit]')].filter(e=>{"
            "if(!new RegExp(re,'i').test((e.innerText||e.textContent||'').trim())||!e.offsetParent)return false;"
            "const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&r.width>5});"
            "if(!els.length)return null;const r=els[0].getBoundingClientRect();"
            "return [r.x+r.width/2,r.y+r.height/2]})()")
        if not pos:
            return False
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=t, x=pos[0], y=pos[1], button="left", clickCount=1)
        return True

    def click_first_input(self, selector):
        pos = self.js(
            "(()=>{const e=document.querySelector(" + json.dumps(selector) + ");"
            "if(!e||!e.offsetParent)return null;const r=e.getBoundingClientRect();"
            "return [r.x+r.width/2,r.y+r.height/2]})()")
        if not pos:
            return False
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=t, x=pos[0], y=pos[1], button="left", clickCount=1)
        return True

    def insert_text(self, text):
        self.call("Input.insertText", text=text)

    def type_digits(self, text):
        """Gõ từng phím số thật (keyDown/keyUp) — khung OTP nhiều ô rời cũng nhận được."""
        for ch in text:
            vk = 0x30 + int(ch)
            self.call("Input.dispatchKeyEvent", type="keyDown", text=ch, key=ch,
                      windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
            self.call("Input.dispatchKeyEvent", type="keyUp", key=ch,
                      windowsVirtualKeyCode=vk, nativeVirtualKeyCode=vk)
            time.sleep(0.08)

    def state(self):
        """'chat' · 'code' · 'landing' · 'blocked' (captcha/chặn — KHÔNG được tự xử lý) · 'loading'"""
        return self.js(
            "(()=>{const t=document.body?document.body.innerText:'';"
            "if(/captcha|unusual activity|verify you.?re human|automated queries|"
            "suspicious activity|too many attempts|temporarily (blocked|locked)|"
            "checkpoint|hoạt động bất thường/i.test(t))return 'blocked';"
            "if(/enter your code|enter the code|nhập mã xác/i.test(t))return 'code';"
            "if(document.querySelector('textarea,[contenteditable=true]'))return 'chat';"
            "if(document.querySelector('input[placeholder*=\"email\" i],"
            "input[placeholder*=\"mobile number\" i]'))return 'landing';"
            "return 'loading'})()")

    def cookies(self):
        r = self.call("Network.getCookies", urls=["https://muse.ai/api/session"])
        out, exp = {}, {}
        for c in r.get("cookies", []):
            if c["name"] in out:
                continue
            out[c["name"]] = c["value"]
            if c.get("expires", -1) > 0:
                exp[c["name"]] = int(c["expires"])
        return out, exp

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def browser_close_gracefully(port):
    info = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10))
    ws = WS(info["webSocketDebuggerUrl"])
    ws.send_text(json.dumps({"id": 1, "method": "Browser.close"}))
    try:
        ws.recv_text()
    except Exception:
        pass
    ws.close()


def port_alive(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3).read()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- Đọc OTP từ accgiare
def fetch_otp(inbox_url, email, since_ts, timeout=120, poll_every=3, log=None):
    """Hòm thư accgiare có sẵn API JSON công khai (không cần đăng nhập) trả
    danh sách mail + mã OTP đã tách sẵn. Chỉ nhận mã của mail đến SAU
    `since_ts` (tránh lấy nhầm mã cũ từ lần chạy trước)."""
    parts = urllib.parse.urlsplit(inbox_url)
    api = urllib.parse.urlunsplit((parts.scheme, parts.netloc, "/api/temp-mail/inbox", "", ""))
    api += "?email=" + urllib.parse.quote(email)
    deadline = time.time() + timeout
    req = urllib.request.Request(api, headers=_UA)
    warned = False
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read())
        except Exception as exc:  # noqa: BLE001
            if log and not warned:
                warned = True
                log(f"   (lỗi gọi API hòm thư accgiare: {exc} — vẫn thử lại tới khi hết giờ)")
            time.sleep(poll_every)
            continue
        best = None
        for m in data.get("messages") or []:
            code = m.get("otp_code")
            ts_s = m.get("received_at")
            if not code or not ts_s:
                continue
            try:
                ts = time.mktime(time.strptime(ts_s, "%Y-%m-%d %H:%M:%S"))
            except ValueError:
                continue
            if ts >= since_ts - 15 and (best is None or ts > best[0]):
                best = (ts, code)
        if best:
            return best[1]
        time.sleep(poll_every)
    return None


def load_sources():
    try:
        with open(SOURCES_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_source(acc_id, email, inbox_url, proxy=None):
    sources = load_sources()
    sources[acc_id] = {"email": email, "inbox_url": inbox_url, "proxy": proxy}
    os.makedirs(os.path.dirname(SOURCES_PATH), exist_ok=True)
    tmp = SOURCES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sources, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SOURCES_PATH)


def m2a_existing_labels():
    code, d = m2a_http("GET", "/admin/accounts")
    if code != 200:
        raise RuntimeError(f"không gọi được muse2api /admin/accounts: HTTP {code} {d}")
    return {str(x.get("label")) for x in d.get("accounts", [])}


def m2a_upload(label, cookies, expires, proxy=None):
    body = {"label": label, "cookies": cookies, "expires": expires}
    if proxy:
        body["proxy"] = proxy
    code, d = m2a_http("POST", "/admin/accounts", body)
    if code != 200:
        raise RuntimeError(f"muse2api từ chối: HTTP {code} {d.get('detail') if isinstance(d, dict) else d}")
    return (d.get("added") or [{}])[0]


def m2a_update_cookies(acc_id, cookies, expires):
    """Cập nhật cookie mới cho 1 acc ĐÃ CÓ trong muse2api (acc bị đăng xuất/lỗi,
    đăng nhập lại rồi vá cookie vào, không tạo acc trùng)."""
    code, d = m2a_http("POST", f"/admin/accounts/{acc_id}/cookies", {"cookies": cookies, "expires": expires})
    if code != 200:
        raise RuntimeError(f"muse2api từ chối cập nhật cookie: HTTP {code} {d.get('detail') if isinstance(d, dict) else d}")
    return d


def m2a_chat_test(acc_id, prompt="bạn có thể làm gì nhỉ", timeout=120):
    """Mở lại acc vừa nhập qua muse2api (engine.chat() thật, đáng tin hơn tự gõ
    tay trong trình duyệt của bước login), hỏi 1 câu, xác nhận có trả lời thật
    rồi mới coi acc đó dùng được. Trả về (ok, reply_hoặc_lý_do_lỗi)."""
    code, d = m2a_http("POST", f"/admin/accounts/{acc_id}/chat_test", {"prompt": prompt}, timeout=timeout)
    if code != 200 or not isinstance(d, dict):
        return False, f"HTTP {code} {d}"
    if d.get("ok"):
        return True, d.get("reply", "")
    return False, d.get("message") or "không rõ lý do"


# ---------------------------------------------------------------- 1 acc
HIDE_WINDOW = False


def login_one(chrome, port, email, inbox_url, proxy, log):
    """`proxy`: dict {"server":..,"username":..,"password":..} hoặc None. Đi qua
    relay cục bộ (proxy.py) để Chrome dùng được cả proxy có mật khẩu mà không
    hiện hộp thoại xin đăng nhập proxy."""
    profile = tempfile.mkdtemp(prefix="muse2api-accgiare-")
    relay = proxymod.HTTPProxyRelay(proxy) if proxy else None
    args_cmd = [chrome, f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                "--no-first-run", "--no-default-browser-check", "--no-sandbox", "--disable-gpu"]
    if relay:
        args_cmd.append(f"--proxy-server={relay.url}")
        log(f"   dùng proxy {proxy.get('server')}")
    if HIDE_WINDOW:
        # Vẫn là Chrome thường (không headless), chỉ đặt cửa sổ ra ngoài màn hình;
        # các cờ còn lại để Chrome không ngủ khi bị coi là khuất.
        args_cmd += ["--window-position=-32000,-32000", "--window-size=1200,900",
                     "--disable-background-timer-throttling",
                     "--disable-backgrounding-occluded-windows",
                     "--disable-renderer-backgrounding"]
    args_cmd += ["--new-window", SITE]
    proc = subprocess.Popen(args_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    try:
        time.sleep(4)
        page = Page(port)
        for reload_i in range(MAX_STUCK_RELOADS + 1):
            deadline = time.time() + 60
            while page.state() == "loading" and time.time() < deadline:
                time.sleep(1)
            st = page.state()
            if st != "loading":
                break
            if reload_i < MAX_STUCK_RELOADS:
                log(f"   trang treo chưa tải xong sau 60s — F5 thử lại (lần {reload_i + 1}/{MAX_STUCK_RELOADS}, có thể proxy chập chờn)…")
                try:
                    page.call("Page.reload", ignoreCache=False)
                except Exception:
                    pass
                time.sleep(STUCK_RELOAD_WAIT)
        if st == "blocked":
            raise CaptchaBlocked("Muse chặn/đòi captcha ngay màn hình đầu — bỏ qua acc này, tự xử lý thủ công")
        if st != "landing":
            raise LoginFailed(f"không thấy màn hình đăng nhập (trạng thái: {st})")
        # Trang vừa hiện form là đã coi "landing", nhưng React vài giây sau mới
        # gắn xong sự kiện onClick/onChange (thấy lỗi hydrate #418 ở console) —
        # thao tác ngay dễ bị rơi, chờ thêm cho chắc (4/5 acc lần chạy đầu bị kẹt
        # đúng kiểu này nên chờ rộng tay hơn hẳn).
        time.sleep(7)

        email_box = 'input[placeholder*="email" i],input[placeholder*="mobile number" i]'

        def _type_email():
            if not page.click_first_input(email_box):
                raise LoginFailed("không tìm thấy ô nhập email")
            time.sleep(0.3)
            page.insert_text(email)
            time.sleep(0.4)
            # Vài lần insertText đầu không ăn do field chưa kịp focus -> thử lại tới
            # khi ô thực sự có đúng giá trị (nếu không, Continue vẫn bấm được nhưng
            # form không submit vì rỗng, kẹt mãi ở màn landing).
            for _ in range(4):
                val = page.js(f"(document.querySelector({json.dumps(email_box)})||{{}}).value||''")
                if val and "@" in val:
                    return
                page.click_first_input(email_box)
                page.insert_text(email)
                time.sleep(0.5)

        _type_email()

        st = "landing"
        request_ts = time.time()
        for reload_i in range(MAX_STUCK_RELOADS + 1):
            # Quan sát thực tế: gõ xong, nút Continue vẫn xám; F5 lại là nó sáng
            # lên ngay (trình duyệt tự khôi phục giá trị ô input + bắn đúng sự
            # kiện validate mà React đang chờ). F5 trước khi bấm, đỡ phải bấm mò.
            try:
                page.call("Page.reload", ignoreCache=False)
            except Exception:
                pass
            time.sleep(STUCK_RELOAD_WAIT if reload_i > 0 else 5)
            val = page.js(f"(document.querySelector({json.dumps(email_box)})||{{}}).value||''")
            if not (val and "@" in val):
                _type_email()

            for attempt in range(4):
                if not page.click_text(r"^continue$|^tiếp tục$"):
                    time.sleep(2)
                    continue
                request_ts = time.time()
                deadline = time.time() + 20
                while time.time() < deadline:
                    st = page.state()
                    if st != "landing":
                        break
                    time.sleep(1)
                if st != "landing":
                    break
                log(f"   bấm Continue lần {attempt + 1} xong vẫn ở màn nhập email, chờ rồi thử lại…")
                time.sleep(3)
            if st != "landing":
                break
            if reload_i < MAX_STUCK_RELOADS:
                log(f"   vẫn kẹt ở màn nhập email sau 4 lần bấm Continue — F5 thử lại"
                    f" (lần {reload_i + 1}/{MAX_STUCK_RELOADS}, có thể proxy chập chờn)…")
        if st == "landing":
            raise LoginFailed(f"vẫn kẹt màn nhập email sau {MAX_STUCK_RELOADS} lần F5 thử lại"
                              " (có thể form không nhận giá trị)")

        for reload_i in range(MAX_STUCK_RELOADS + 1):
            deadline = time.time() + 30
            while st == "loading" and time.time() < deadline:
                st = page.state()
                time.sleep(1)
            if st != "loading":
                break
            if reload_i < MAX_STUCK_RELOADS:
                log(f"   treo sau khi gửi email — F5 thử lại (lần {reload_i + 1}/{MAX_STUCK_RELOADS},"
                    " có thể proxy chập chờn)…")
                try:
                    page.call("Page.reload", ignoreCache=False)
                except Exception:
                    pass
                time.sleep(STUCK_RELOAD_WAIT)
                st = page.state()
        if st == "blocked":
            raise CaptchaBlocked("Muse chặn/đòi captcha sau khi nhập email — bỏ qua acc này")
        if st != "code" and st != "chat":
            raise LoginFailed(f"gửi email xong nhưng không vào màn nhập mã (trạng thái: {st})")

        if st == "code":
            log("   chờ mã OTP từ hòm thư accgiare…")
            code = fetch_otp(inbox_url, email, request_ts, timeout=30, poll_every=3, log=log)
            if not code:
                log("   chưa thấy mã sau 30s — bấm Resend code rồi chờ tiếp…")
                page.click_text(r"^resend code$|^gửi lại mã$")
                time.sleep(2)
                code = fetch_otp(inbox_url, email, request_ts, timeout=90, poll_every=3, log=log)
            if not code:
                raise LoginFailed("không thấy mã OTP trong hòm thư accgiare (đã thử Resend, vẫn quá hạn)")
            log(f"   nhận mã OTP, đang nhập…")

            def _submit_otp():
                if not page.click_first_input('input[type=tel],input[inputmode=numeric],input[maxlength="1"],input[autocomplete="one-time-code"]'):
                    page.js("document.body.click()")
                page.type_digits(code)
                time.sleep(1)
                page.click_text(r"^next$|^tiếp theo$|^submit$|^xác nhận$")

            _submit_otp()
            for reload_i in range(MAX_STUCK_RELOADS + 1):
                deadline = time.time() + 60
                while time.time() < deadline:
                    st = page.state()
                    if st in ("chat", "blocked"):
                        break
                    time.sleep(1.5)
                if st in ("chat", "blocked"):
                    break
                if reload_i < MAX_STUCK_RELOADS:
                    log(f"   treo sau khi nhập mã — F5 thử lại (lần {reload_i + 1}/{MAX_STUCK_RELOADS},"
                        " có thể proxy chập chờn)…")
                    try:
                        page.call("Page.reload", ignoreCache=False)
                    except Exception:
                        pass
                    time.sleep(STUCK_RELOAD_WAIT)
                    st = page.state()
                    if st == "code":        # F5 làm mất mã đã gõ — nhập lại cùng mã (vẫn còn hạn)
                        _submit_otp()
            if st == "blocked":
                raise CaptchaBlocked("Muse chặn/đòi captcha sau khi nhập mã — bỏ qua acc này")
            if st != "chat":
                raise LoginFailed(f"nhập mã xong nhưng chưa vào được chat (trạng thái cuối: {st})")

        time.sleep(4)
        ck, exp = page.cookies()
        if not ck.get(ESSENTIAL):
            raise LoginFailed("vào được chat nhưng thiếu cookie phiên chính (hatch_sess)")
        return ck, exp
    finally:
        if page:
            page.close()
        try:
            browser_close_gracefully(port)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
        for _ in range(30):
            if not port_alive(port):
                break
            time.sleep(1)
        shutil.rmtree(profile, ignore_errors=True)
        if relay:
            relay.close()


def open_session(acc_id):
    """Mở cửa sổ Chrome đăng nhập sẵn bằng cookie của 1 acc để người dùng tự xem.
    Đóng cửa sổ thì cookie mới nhất được lưu lại, nên đăng nhập tay trong cửa sổ
    đó cũng cứu được acc bị đăng xuất."""
    with open(os.path.join(layout.data_dir(ROOT), "accounts.json"), encoding="utf-8") as f:
        accs = json.load(f)
    accs = accs if isinstance(accs, list) else accs.get("accounts", list(accs.values()))
    acc = next((x for x in accs if str(x.get("id")) == acc_id), None)
    chrome = find_chrome()
    if not acc or not chrome:
        say("✗ không thấy tài khoản hoặc không tìm thấy Chrome/Edge")
        return 2
    proxy = acc.get("proxy") if (acc.get("proxy") or {}).get("server") else None
    relay = proxymod.HTTPProxyRelay(proxy) if proxy else None
    port, profile = _free_port(), tempfile.mkdtemp(prefix="muse2api-open-")
    args = [chrome, f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check"]
    if relay:
        args.append(f"--proxy-server={relay.url}")
    proc = subprocess.Popen(args + ["about:blank"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    page, latest = None, None
    try:
        page = Page(port)
        for name, value in (acc.get("cookies") or {}).items():
            exp = float((acc.get("cookies_exp") or {}).get(name) or 0)
            for domain in (".muse.ai", "muse.ai"):
                try:
                    page.call("Network.setCookie", name=name, value=value, domain=domain,
                              path="/", secure=True,
                              expires=exp if exp > time.time() + 3600 else time.time() + 7 * 86400)
                except RuntimeError:    # cookie Chrome không nhận: bỏ qua như engine.py
                    say(f"   bỏ qua cookie {name} ({domain})")
        page.call("Page.navigate", url=SITE)
        while port_alive(port):
            time.sleep(3)
            try:
                if page.state() == "chat":
                    cookies, expires = page.cookies()
                    if ESSENTIAL in cookies:
                        latest = (cookies, expires)
            except Exception:  # noqa: BLE001 - đang chuyển trang hoặc vừa đóng tab
                page.close()
                try:
                    page = Page(port) if port_alive(port) else page
                except Exception:  # noqa: BLE001
                    pass
        if latest and latest[0] != acc.get("cookies"):
            m2a_update_cookies(acc_id, *latest)
            say("✓ đã lưu cookie mới")
    finally:
        if page:
            page.close()
        if proc.poll() is None and port_alive(port):
            proc.kill()
        if relay and hasattr(relay, "close"):
            relay.close()
        shutil.rmtree(profile, ignore_errors=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", nargs="?", help="file text, mỗi dòng: email|link_hom_thu"
                     " (bỏ trống nếu dùng --relogin-failed)")
    ap.add_argument("--relogin-failed", action="store_true",
                     help="không đọc file: tự quét các acc muse2api đã nhập bằng tool này"
                     " (có lưu trong data/muse2api/accgiare_sources.json) mà đang lỗi (ok=false),"
                     " đăng nhập lại bằng đúng email/hòm thư cũ rồi vá cookie mới vào acc đó")
    ap.add_argument("--label-prefix", default="")
    ap.add_argument("--proxy-from", default="", help="ghim proxy của 1 acc nhãn cụ thể cho MỌI acc mới"
                     " (mặc định: mỗi acc mới lấy NGẪU NHIÊN 1 proxy trong số acc Muse đang có sẵn)")
    ap.add_argument("--no-proxy", action="store_true", help="không gắn proxy nào, đăng nhập thẳng")
    ap.add_argument("--delay", type=float, default=5.0)
    ap.add_argument("--keep-open", action="store_true")
    ap.add_argument("--no-chat-test", action="store_true",
                    help="không hỏi thử sau khi nhập (bước này mất vài phút mỗi acc)")
    ap.add_argument("--hidden", action="store_true", help="ẩn cửa sổ Chrome khi đăng nhập")
    ap.add_argument("--open", metavar="ID", help="mở cửa sổ Chrome đăng nhập sẵn bằng 1 acc")
    a = ap.parse_args()
    global HIDE_WINDOW
    HIDE_WINDOW = a.hidden
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

    if not M2A_KEY:
        say("✗ chưa có MUSE2API_KEY trong .env — mở muse2api 1 lần để nó tự tạo key rồi chạy lại")
        return 2
    if a.open:
        return open_session(a.open)
    chrome = find_chrome()
    if not chrome:
        say("✗ không tìm thấy Chrome/Edge — cài Chrome rồi chạy lại")
        return 3

    def _clean(p):
        return {k: v for k, v in p.items() if k in ("server", "username", "password") and v} if p else None

    def _load_accounts_json():
        try:
            accs = json.load(open(os.path.join(layout.data_dir(ROOT), "accounts.json"), encoding="utf-8"))
            return accs if isinstance(accs, list) else accs.get("accounts", list(accs.values()))
        except OSError:
            return []

    pinned_proxy = None
    proxy_pool = []
    if a.no_proxy:
        say("Không gắn proxy (--no-proxy): đăng nhập thẳng bằng IP máy này.")
    elif a.proxy_from:
        accs = _load_accounts_json()
        src = next((x for x in accs if str(x.get("label")) == a.proxy_from), None)
        pinned_proxy = _clean((src or {}).get("proxy"))
        say(f"Proxy gắn cho MỌI acc mới: {'giống acc ' + a.proxy_from + ' (' + pinned_proxy['server'] + ')' if pinned_proxy else 'không có (không thấy acc mẫu có proxy)'}")
    else:
        accs = _load_accounts_json()
        proxy_pool = [_clean(x.get("proxy")) for x in accs if (x.get("proxy") or {}).get("server")]
        say(f"Mỗi acc mới sẽ lấy ngẫu nhiên 1 trong {len(proxy_pool)} proxy Muse đang dùng"
            if proxy_pool else "Không thấy acc Muse nào đang gán proxy — đăng nhập thẳng bằng IP máy này.")

    def pick_proxy():
        if a.no_proxy:
            return None
        if a.proxy_from:
            return pinned_proxy
        return random.choice(proxy_pool) if proxy_pool else None

    if a.relogin_failed:
        sources = load_sources()
        if not sources:
            say(f"✗ chưa có acc nào được lưu nguồn ({SOURCES_PATH}) — chỉ acc nhập bằng chính tool này"
                " (từ bản cập nhật này trở đi) mới tự đăng nhập lại được")
            return 6
        code, d = m2a_http("GET", "/admin/accounts")
        if code != 200:
            say(f"✗ không gọi được muse2api /admin/accounts: HTTP {code} {d}")
            return 5
        by_id = {str(x.get("id")): x for x in d.get("accounts", [])}
        targets = [(aid, src) for aid, src in sources.items()
                   if aid in by_id and by_id[aid].get("ok") is False]
        if not targets:
            say("Không có acc nào (trong số acc đã lưu nguồn) đang bị lỗi — không cần làm gì.")
            return 0
        say(f"Tìm thấy {len(targets)} acc đang lỗi có lưu nguồn, tự đăng nhập lại từng acc…")
        ok, fail = [], []
        for i, (aid, src) in enumerate(targets):
            email, inbox_url = src["email"], src["inbox_url"]
            acc_proxy = src.get("proxy") if not a.no_proxy else None
            say(f"[{email}] (acc {aid}) đăng nhập lại…")
            try:
                ck, exp = login_one(chrome, _free_port(), email, inbox_url, acc_proxy, say)
                m2a_update_cookies(aid, ck, exp)
                say(f"[{email}] ✓ đã vá cookie mới cho acc {aid}")
                say("   đang hỏi thử 'bạn có thể làm gì nhỉ' để xác nhận acc trả lời được…")
                chat_ok, chat_info = m2a_chat_test(aid)
                if not chat_ok:
                    say(f"   thử lại 1 lần (lần đầu: {chat_info})…")
                    time.sleep(5)
                    chat_ok, chat_info = m2a_chat_test(aid)
                say(f"   ✓ acc trả lời bình thường: {chat_info[:150]}" if chat_ok
                    else f"   ⚠ chưa xác nhận trả lời được: {chat_info}")
                ok.append(email)
            except CaptchaBlocked as exc:
                say(f"[{email}] ⛔ {exc} — KHÔNG thử né, bạn tự đăng nhập tay acc này nếu cần")
                fail.append((email, str(exc)))
            except Exception as exc:  # noqa: BLE001
                say(f"[{email}] ✗ {exc}")
                fail.append((email, str(exc)[:200]))
            if i < len(targets) - 1:
                time.sleep(a.delay)
        say(f"XONG: đăng nhập lại {len(ok)} · lỗi {len(fail)}")
        for email, e in fail:
            say(f"   lỗi {email}: {e}")
        return 0

    if not a.file:
        say("✗ thiếu file danh sách acc (hoặc dùng --relogin-failed)")
        return 4
    rows = []
    with open(a.file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or "|" not in line:
                continue
            email, url = line.split("|", 1)
            rows.append((email.strip(), url.strip()))
    if not rows:
        say("✗ file rỗng hoặc sai định dạng (cần: email|link_hom_thu mỗi dòng)")
        return 4

    try:
        have = m2a_existing_labels()
    except Exception as exc:  # noqa: BLE001
        say(f"✗ {exc}")
        return 5

    ok, skip, fail = [], [], []
    for i, (email, inbox_url) in enumerate(rows):
        label = a.label_prefix + email
        if label in have:
            say(f"[{email}] đã có trong muse2api — bỏ qua")
            skip.append(email)
            continue
        say(f"[{email}] đăng nhập…")
        acc_proxy = pick_proxy()
        try:
            ck, exp = login_one(chrome, _free_port(), email, inbox_url, acc_proxy, say)
            acc = m2a_upload(label, ck, exp, acc_proxy)
            save_source(acc["id"], email, inbox_url, acc_proxy)
            say(f"[{email}] ✓ đã nhập acc {acc.get('id')} · {acc.get('cookie_count', len(ck))} cookie")
            if not a.no_chat_test:
                say("   đang hỏi thử 'bạn có thể làm gì nhỉ' để xác nhận acc trả lời được…")
                chat_ok, chat_info = m2a_chat_test(acc["id"])
                if not chat_ok:
                    say(f"   thử lại 1 lần (lần đầu: {chat_info})…")
                    time.sleep(5)
                    chat_ok, chat_info = m2a_chat_test(acc["id"])
                if chat_ok:
                    say(f"   ✓ acc trả lời bình thường: {chat_info[:150]}")
                else:
                    say(f"   ⚠ acc nhập được nhưng chưa xác nhận trả lời được: {chat_info}"
                        " (có thể do proxy chung đang quá tải, không hẳn acc hỏng)")
            ok.append(email)
        except CaptchaBlocked as exc:
            say(f"[{email}] ⛔ {exc} — KHÔNG thử né, bạn tự đăng nhập tay acc này nếu cần")
            fail.append((email, str(exc)))
        except Exception as exc:  # noqa: BLE001
            say(f"[{email}] ✗ {exc}")
            fail.append((email, str(exc)[:200]))
        if i < len(rows) - 1:
            time.sleep(a.delay)

    say(f"XONG: nhập {len(ok)} · bỏ qua (đã có) {len(skip)} · lỗi {len(fail)}")
    for email, e in fail:
        say(f"   lỗi {email}: {e}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\n[*] đã dừng.")
        sys.exit(130)
