"""Tự nhập acc Muse từ các profile HT Browser vào muse2api — không cần cài tiện ích.

Mỗi profile:  mở bằng "Gắn" (API HT Browser, có cổng DevTools) → vào muse.ai → nếu chưa
đăng nhập thì bấm "Log in" (chọn đúng tài khoản đã lưu, không cần mật khẩu) → đọc cookie
muse.ai → POST /admin/accounts (y như tiện ích) kèm proxy giống acc mẫu → đóng Chrome
ÊM bằng lệnh Browser.close (Chrome tự lưu phiên rồi thoát, KHÔNG kill tiến trình).

Dùng:  venv\\Scripts\\python tools\\ht_import_muse.py 11 100
       (tuỳ chọn) --proxy-from 10   lấy proxy của acc có nhãn "10" trong muse2api (mặc định)
                  --no-proxy        không gắn proxy
Acc nào đã có trong muse2api (cùng nhãn) thì bỏ qua — chạy lại thoải mái.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import layout  # noqa: E402
HT = os.environ.get("HT_API", "http://127.0.0.1:8790")
ESSENTIAL = "hatch_sess"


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


def http(method, url, body=None, headers=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except ValueError:
            return e.code, {"detail": txt[:300]}


class HTBrowser:
    def __init__(self):
        _, d = http("GET", HT + "/api/token")
        self.h = {d.get("header", "X-Persona-Token"): d["token"]}

    def profiles(self):
        _, d = http("GET", HT + "/api/profiles", headers=self.h)
        return d if isinstance(d, list) else d.get("profiles", [])

    def status(self, pid):
        p = next((p for p in self.profiles() if p["id"] == pid), None)
        return (p or {}).get("status")

    def stop(self, pid):
        http("POST", HT + f"/api/profiles/{pid}/stop", None, self.h)

    def attach(self, pid):
        code, d = http("POST", HT + f"/api/profiles/{pid}/attach", {}, self.h, timeout=300)
        if code != 200:
            raise RuntimeError(f"HT Browser không mở được profile: {d.get('detail') if isinstance(d, dict) else d}")
        return d


class Page:
    """Kết nối CDP tới tab muse.ai (hoặc tab đầu tiên)."""

    def __init__(self, port):
        self.port = port
        deadline = time.time() + 30
        while True:
            ts = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10))
            pages = [t for t in ts if t["type"] == "page" and not t["url"].startswith(("chrome", "devtools"))]
            if pages or time.time() > deadline:
                break
            time.sleep(1)
        if not pages:                        # chỉ có tab "New tab" (Chrome đóng sai cách lần trước) → dùng nó, vào muse.ai
            nt = [t for t in ts if t["type"] == "page" and re.match(r"chrome://(newtab|new-tab-page)|about:blank", t["url"])]
            if nt:
                ws = websocket.create_connection(nt[0]["webSocketDebuggerUrl"], timeout=15, suppress_origin=True)
                ws.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": "https://muse.ai/"}}))
                try:
                    ws.recv()
                finally:
                    ws.close()
                time.sleep(3)
                ts = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=10))
                pages = [t for t in ts if t["type"] == "page" and "muse.ai" in t["url"]]
        if not pages:                        # tab bị đóng / chưa có → tự mở tab muse.ai mới
            req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?https://muse.ai/", method="PUT")
            pages = [json.load(urllib.request.urlopen(req, timeout=15))]
            time.sleep(3)
        t = next((t for t in pages if "muse.ai" in t["url"]), pages[0])
        self.ws_url = t["webSocketDebuggerUrl"]
        self.ws = websocket.create_connection(self.ws_url, timeout=15, suppress_origin=True)
        self._id = 0

    def reconnect(self):
        """Nối lại tab cũ; tab mất rồi thì mở lại tab muse.ai mới."""
        try:
            self.ws.close()
        except Exception:
            pass
        try:
            self.ws = websocket.create_connection(self.ws_url, timeout=15, suppress_origin=True)
        except Exception:
            fresh = Page(self.port)
            self.ws, self.ws_url, self._id = fresh.ws, fresh.ws_url, 0

    def call(self, method, **params):
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get("id") == self._id:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error']}")
                return m.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    def cookies(self):
        r = self.call("Network.getCookies", urls=["https://muse.ai/api/session"])
        out, exp = {}, {}
        for c in r["cookies"]:
            if c["name"] in out:
                continue
            out[c["name"]] = c["value"]
            if c.get("expires", -1) > 0:
                exp[c["name"]] = int(c["expires"])
        return out, exp

    def click_login(self):
        """Click thật (chuột) vào nút "Đăng nhập"/"Log in" ĐANG HIỆN TRONG MÀN HÌNH — không cuộn trang.
        Có khung chọn tài khoản thì lấy nút thấp nhất trong màn hình (= nút xanh trong khung),
        tránh nút ở chân trang (ngoài màn hình) và nút nổi "Tìm hiểu thêm"."""
        pos = self.js("(()=>{const re=/^(log ?in|đăng nhập)$/i;"
                      "const els=[...document.querySelectorAll('a,button,[role=button]')].filter(e=>{"
                      "if(!re.test((e.innerText||'').trim())||!e.offsetParent)return false;"
                      "const r=e.getBoundingClientRect();if(r.top<0||r.bottom>innerHeight||r.width<10)return false;"
                      "const c=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return c===e||e.contains(c)});"
                      "if(!els.length)return null;els.sort((a,b)=>a.getBoundingClientRect().y-b.getBoundingClientRect().y);"
                      "const r=els[els.length-1].getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()")
        if not pos:
            return False
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", type=t, x=pos[0], y=pos[1], button="left", clickCount=1)
        return True

    def state(self):
        """'chat' · 'chooser' (khung chọn tài khoản) · 'landing' · 'code' (đòi mã/mật khẩu) · 'loading'"""
        return self.js("(()=>{const t=document.body?document.body.innerText:'';"
                       "const btn=[...document.querySelectorAll('a,button,[role=button]')].some(e=>"
                       "/^(log ?in|đăng nhập)$/i.test((e.innerText||'').trim())&&e.offsetParent&&"
                       "e.getBoundingClientRect().top>=0&&e.getBoundingClientRect().bottom<=innerHeight);"
                       "if(/Enter your code|enter the code|Nhập mã|Use password instead|Dùng mật khẩu|Enter your password|Nhập mật khẩu/i.test(t))return 'code';"
                       "if(/Log into Muse|Đăng nhập vào Muse/.test(t))return btn?'chooser':'loading';"
                       "if(document.querySelector('textarea,[contenteditable=true]'))return 'chat';"
                       "if(btn)return 'landing';return 'loading'})()")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def port_alive(port):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=3).read()
        return True
    except Exception:
        return False


def browser_close_gracefully(port):
    """Browser.close = như người dùng bấm nút X: Chrome lưu cookie/phiên rồi tự thoát."""
    info = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=10))
    ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
    ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
    try:
        ws.recv()
    except Exception:
        pass
    try:
        ws.close()
    except Exception:
        pass


class NeedsCode(RuntimeError):
    pass


def login(page, log):
    """Đăng nhập (nếu cần) và CHỜ VÀO TỚI MÀN HÌNH CHAT rồi mới trả cookie.
    Proxy nghẽn làm trang tải chậm/treo → tự F5 (tối đa 3 lần)."""
    if "muse.ai" not in (page.js("location.href") or ""):
        page.call("Page.navigate", url="https://muse.ai/")
    last_reload = last_click = 0
    reloads, clicks, clicked = 0, 0, set()   # clicked: các màn đã bấm (màn mới → bấm ngay)
    stuck_since = time.time()                # mốc tính "đứng yên không tiến triển"
    last_st = None
    deadline = time.time() + 300
    while time.time() < deadline:
        try:
            st = page.state()
        except Exception:                    # kết nối điều khiển lỗi/treo (hay gặp sau F5) → nối lại
            try:
                page.reconnect()
            except Exception:
                pass
            st = "loading"
        if st != last_st:
            last_st, stuck_since = st, time.time()
        if st == "code":                     # Muse đòi mã xác minh email / mật khẩu → người dùng tự làm, KHÔNG bấm tiếp
            raise NeedsCode("cần mã xác minh email / mật khẩu — bạn tự đăng nhập profile này")
        if st == "chat":
            time.sleep(5)                    # để trang chat tải xong, cookie ổn định
            ck, exp = page.cookies()
            if ck.get(ESSENTIAL):
                return ck, exp
        elif st in ("chooser", "landing") and clicks < 6                 and (st not in clicked or time.time() - stuck_since > 25):
            ok = page.click_login()
            if not ok:                       # nút chưa hiện → coi như đang tải, để đồng hồ F5 chạy tiếp
                time.sleep(1.5)
                continue
            clicks += 1
            clicked.add(st)
            last_click = time.time()
            stuck_since = time.time()
            log(f"   bấm {'Đăng nhập trong khung tài khoản' if st == 'chooser' else 'Đăng nhập (đầu trang)'}")
            time.sleep(4)
            continue
        # khung xám (đang tải) quá 10s = treo do proxy nghẽn → F5 ngay; kẹt ở màn khác quá 30s cũng F5
        # khung xám 10s = treo → F5; ngay sau F5 cho trang 20s để tải qua proxy chậm
        # vừa bấm Đăng nhập → trang xám là đang vào chat, cho 30s; vừa F5 → 20s; còn lại 10s
        wait_loading = 30 if time.time() - last_click < 30 else (20 if time.time() - last_reload < 20 else 10)
        if time.time() - stuck_since > (wait_loading if st == "loading" else 30) and reloads < 6:
            reloads += 1
            log(f"   trang {'xám chưa tải' if st == 'loading' else 'đứng ở ' + repr(st)} → F5 lần {reloads}")
            last_reload = time.time()
            try:
                page.call("Page.reload", ignoreCache=False)
            except Exception:
                pass
            clicks = 0
            clicked.clear()
            last_st, stuck_since = None, time.time()
            time.sleep(6)
            continue
        time.sleep(1.5)
    raise RuntimeError(f"Chưa vào được màn hình chat (trạng thái cuối: {last_st}, đã F5 {reloads} lần)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start", type=int)
    ap.add_argument("end", type=int)
    ap.add_argument("--folder", default="Muse 1K")
    ap.add_argument("--proxy-from", default="10")
    ap.add_argument("--no-proxy", action="store_true")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

    def log(msg):
        print(time.strftime("%H:%M:%S ") + msg, flush=True)

    auth = {"Authorization": f"Bearer {M2A_KEY}"}
    _, d = http("GET", M2A + "/admin/accounts", headers=auth)
    have = {str(x.get("label")) for x in d["accounts"]}
    proxy = None
    if not a.no_proxy:
        accs = json.load(open(os.path.join(layout.data_dir(ROOT), "accounts.json"), encoding="utf-8"))
        accs = accs if isinstance(accs, list) else accs.get("accounts", list(accs.values()))
        src = next((x for x in accs if str(x.get("label")) == a.proxy_from), None)
        proxy = (src or {}).get("proxy") or None
        log(f"Proxy gắn cho acc mới: {'giống acc ' + a.proxy_from + ' (' + proxy['server'] + ')' if proxy else 'không có'}")

    ht = HTBrowser()
    num = lambda n: int(re.findall(r"\d+", n)[-1])
    profs = {num(p["name"]): p for p in ht.profiles()
             if p.get("folder") == a.folder and re.match(r"(?i)^muse\s*-\s*\d+$", p.get("name", ""))}
    ok, skip, fail = [], [], []
    for n in range(a.start, a.end + 1):
        p = profs.get(n)
        if not p:
            log(f"[{n}] không có profile Muse-{n} trong mục {a.folder}")
            fail.append((n, "không có profile"))
            continue
        if str(n) in have:
            log(f"[{n}] đã có trong muse2api — bỏ qua")
            skip.append(n)
            continue
        log(f"[{n}] mở {p['name']} …")
        port = None
        try:
            info = ht.attach(p["id"])
            port = info["port"]
            time.sleep(4)
            page = Page(port)
            try:
                for tries in range(3):
                    try:
                        ck, exp = login(page, log)
                        break
                    except (websocket.WebSocketException, ConnectionError, OSError) as exc:
                        if tries == 2:
                            raise
                        log(f"   mất kết nối tab ({exc}) → mở lại tab muse.ai, làm lại")
                        page.reconnect()
                        if "muse.ai" not in (page.js("location.href") or ""):
                            page.call("Page.navigate", url="https://muse.ai/")
            finally:
                page.close()
            body = {"label": str(n), "cookies": ck, "expires": exp}
            if proxy:
                body["proxy"] = {k: v for k, v in proxy.items() if k in ("server", "username", "password") and v}
            code, r = http("POST", M2A + "/admin/accounts", body, auth)
            if code != 200:
                raise RuntimeError(f"muse2api từ chối: HTTP {code} {r.get('detail') if isinstance(r, dict) else r}")
            acc = (r.get("added") or [{}])[0]
            log(f"[{n}] ✓ đã nhập acc {acc.get('id')} · {acc.get('cookie_count', len(ck))} cookie"
                + (f" · lưu ý: {r['warning']}" if r.get("warning") else ""))
            ok.append(n)
        except Exception as exc:  # noqa: BLE001
            log(f"[{n}] ✗ {exc}")
            fail.append((n, str(exc)[:200]))
        finally:
            if port:
                try:
                    browser_close_gracefully(port)
                except Exception as exc:  # noqa: BLE001
                    log(f"[{n}]   không gửi được lệnh đóng: {exc}")
                closed_at = None
                for _ in range(45):   # chờ Chrome tự thoát (tối đa ~90s)
                    time.sleep(2)
                    if ht.status(p["id"]) != "running":
                        log(f"[{n}]   đã đóng Chrome êm")
                        break
                    if closed_at is None and not port_alive(port):
                        closed_at = time.time()          # Chrome đã thoát hẳn
                    if closed_at and time.time() - closed_at > 10:
                        # Chrome đã tắt êm nhưng tiến trình "Gắn" của HT Browser bị treo → nhờ HT dọn
                        # (lúc này không còn Chrome nào để kill, chỉ dọn tiến trình treo)
                        ht.stop(p["id"])
                        log(f"[{n}]   đã đóng Chrome êm (dọn tiến trình Gắn bị treo)")
                        break
                else:
                    log(f"[{n}]   ⚠ Chrome chưa đóng hẳn sau 90s — để nguyên, không kill")
        time.sleep(2)
    log(f"XONG: nhập {len(ok)} · bỏ qua {len(skip)} · lỗi {len(fail)}")
    for n, e in fail:
        log(f"   lỗi Muse-{n}: {e}")


if __name__ == "__main__":
    main()
