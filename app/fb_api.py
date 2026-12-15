"""Gọi Facebook: đăng video lên Page, lấy token Page, xoá bài. Qua proxy +
cookie riêng của từng Page. Trích từ fb_story_poster.py của tool đăng bài."""

import json
import os
import random
import re
import time
from datetime import timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

try:
    from curl_cffi import requests as cffi_requests
    from curl_cffi import CurlMime
    _CFFI_AVAILABLE = True
except ImportError:
    cffi_requests = None
    CurlMime = None
    _CFFI_AVAILABLE = False


def build_proxies(proxy: str, protocol: str):
    """Chuỗi proxy -> dict proxies cho requests/curl_cffi, hoặc None.
    Chấp nhận các dạng:
      host:port
      host:port:user:pass   (dạng phổ biến của shop bán proxy)
      user:pass@host:port
      socks5://user:pass@host:port  (đã có scheme thì giữ nguyên)
    protocol mặc định http."""
    proxy = (proxy or "").strip()
    if not proxy:
        return None
    protocol = (protocol or "http").strip().lower()
    if protocol not in ("http", "https", "socks5", "socks5h"):
        print(f"  Cảnh báo: giao thức proxy '{protocol}' lạ, dùng mặc định http.")
        protocol = "http"
    if "://" in proxy:
        url = proxy
    elif proxy.count(":") == 3:
        # dạng host:port:user:pass (phổ biến của shop bán proxy).
        # Kiểm tra dạng này TRƯỚC dạng có "@" để mật khẩu chứa "@"
        # (vd host:port:user:p@ss) không bị hiểu nhầm thành dạng
        # user:pass@host:port.
        host, port, user, pw = proxy.split(":")
        url = (f"{protocol}://{quote(user, safe='')}:{quote(pw, safe='')}"
               f"@{host}:{port}")
    elif "@" in proxy:
        # dạng user:pass@host:port
        url = f"{protocol}://{proxy}"
    else:
        parts = proxy.split(":")
        if len(parts) == 2:
            url = f"{protocol}://{proxy}"
        else:
            print("  Cảnh báo: định dạng proxy không nhận ra, thử dùng nguyên dạng.")
            url = f"{protocol}://{proxy}"
    return {"http": url, "https": url}


def proxy_display(proxy: str, protocol: str) -> str:
    """Chuỗi proxy để in log: chỉ hiện host:port, giấu user/pass."""
    proxy = (proxy or "").strip()
    if not proxy:
        return "không"
    p = proxy.split("://", 1)[1] if "://" in proxy else proxy
    if "@" in p:
        p = p.rsplit("@", 1)[1]
    parts = p.split(":")
    hostport = ":".join(parts[:2]) if len(parts) >= 2 else p
    has_auth = "@" in proxy or len(proxy.split(":")) == 4
    return f"{hostport} ({(protocol or 'http').strip().lower()}" \
           f"{', có auth' if has_auth else ''})"


def _socks5h_variant(proxies):
    """Đổi socks5:// -> socks5h:// trong dict proxies, hoặc None nếu
    proxy không dùng socks5."""
    if not proxies:
        return None
    url = proxies.get("https") or proxies.get("http") or ""
    if not url.startswith("socks5://"):
        return None
    return {k: v.replace("socks5://", "socks5h://", 1) for k, v in proxies.items()}


# Nghỉ giữa các lần thử lại khi Facebook lỗi thoáng qua (lỗi mạng,
# 429/5xx, rate-limit): thử lại tối đa 3 lần, nghỉ 5s -> 15s -> 30s
# (giống cơ chế retry của fb_page_tool.py). Test có thể gán (0, 0, 0)
# để chạy nhanh.
FB_RETRY_BACKOFFS = (5, 15, 30)


GRAPH_VERSION = "v27.0"


BASE_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"


BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json",
}


_TZ_WARNED = set()


def get_tz(name: str):
    """ZoneInfo cho múi giờ Mỹ. Windows cần pip install tzdata; nếu chưa
    có thì dùng tạm UTC-5 (giờ miền Đông mùa đông, đúng từ tháng 11 tới
    tháng 3) để tool vẫn chạy được, kèm cảnh báo (mỗi tên múi giờ chỉ
    cảnh báo 1 lần trong 1 lần chạy, tránh spam log)."""
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name not in _TZ_WARNED:
            _TZ_WARNED.add(name)
            print(f"CẢNH BÁO: không tìm thấy múi giờ '{name}' (chưa cài tzdata).")
            print("  Dùng tạm UTC-5 (giờ miền Đông mùa đông). Để giờ chính xác")
            print("  quanh năm, cài: py -m pip install tzdata")
        return timezone(timedelta(hours=-5))


def _do_request(method, url, kwargs):
    """1 lần GET/POST/DELETE qua curl_cffi (giả Chrome) nếu có, không thì
    requests."""
    try:
        lib = cffi_requests if _CFFI_AVAILABLE else requests
        fn = {"GET": lib.get, "POST": lib.post, "DELETE": lib.delete}[method]
        if _CFFI_AVAILABLE:
            return fn(url, impersonate="chrome", **kwargs)
        return fn(url, **kwargs)
    except requests.RequestException:
        raise
    except Exception as e:
        raise requests.RequestException(str(e)) from e


def _to_curl_mime(data, files):
    """Chuyển (data dict + files dict kiểu requests) thành CurlMime cho
    curl_cffi. files: {"field": ("ten.jpg", bytes, "image/jpeg")} hoặc
    {"field": bytes}. Gộp cả data (access_token, published...) vào
    multipart để body giống hệt requests (data + files) — và không
    truyền data= riêng nữa để khỏi bị trùng field trên các bản
    curl_cffi tự gộp data vào multipart."""
    mp = CurlMime()
    for k, v in (data or {}).items():
        if v is None:
            continue
        mp.addpart(name=str(k),
                   data=v if isinstance(v, bytes) else str(v).encode())
    for field, spec in (files or {}).items():
        if isinstance(spec, tuple):
            filename, content = spec[0], spec[1]
            ctype = spec[2] if len(spec) > 2 else None
        else:
            filename, content, ctype = None, spec, None
        if isinstance(content, os.PathLike):
            # File lớn (video): curl đọc thẳng từ đĩa, không nạp vào RAM.
            mp.addpart(name=field, filename=filename, content_type=ctype,
                       local_path=os.fspath(content))
            continue
        if isinstance(content, str):
            content = content.encode()
        mp.addpart(name=field, filename=filename, content_type=ctype,
                   data=content)
    return mp


def _requests_files(files):
    """files kiểu requests; nội dung là đường dẫn (video) thì mở file.
    Trả về (files_dict, [handle cần đóng])."""
    out, handles = {}, []
    for field, spec in files.items():
        if isinstance(spec, tuple) and len(spec) > 1 and isinstance(spec[1], os.PathLike):
            fh = open(spec[1], "rb")
            handles.append(fh)
            out[field] = (spec[0], fh) + tuple(spec[2:])
        else:
            out[field] = spec
    return out, handles


def _fb_request(method, url, params=None, data=None, timeout=60, cookies="", proxies=None,
                fallback_socks5h=True, files=None):
    """GET/POST qua curl_cffi (giả Chrome) nếu có, không thì requests.
    Cookie CHỈ gửi tới graph.facebook.com. Proxy (nếu có) chỉ dùng cho
    Facebook, không dùng cho việc khác.
    Nếu proxy socks5 lỗi (vd curl 97 'cannot complete SOCKS5 connection'
    vì máy phân giải graph.facebook.com ra IP mà proxy không tới được),
    tự thử lại 1 lần bằng socks5h (proxy tự phân giải DNS).
    Upload file: requests dùng files=, curl_cffi bắt dùng
    multipart=CurlMime (files= sẽ lỗi 'files is not supported')."""
    headers = dict(BROWSER_HEADERS)
    if cookies and "graph.facebook.com" in url:
        headers["Cookie"] = cookies.strip()
    kwargs = {"params": params, "data": data, "headers": headers, "timeout": timeout}
    _handles = []
    if files:
        if _CFFI_AVAILABLE:
            kwargs["multipart"] = _to_curl_mime(data, files)
            kwargs["data"] = None
        else:
            kwargs["files"], _handles = _requests_files(files)
    if proxies:
        kwargs["proxies"] = proxies
    try:
        try:
            return _do_request(method, url, kwargs)
        except requests.RequestException as e:
            if not fallback_socks5h:
                raise
            alt = _socks5h_variant(proxies)
            if alt is None:
                raise
            print("  Proxy socks5 lỗi, thử lại bằng socks5h...")
            kwargs["proxies"] = alt
            if "multipart" in kwargs:
                # CurlMime build lại cái mới cho lần thử lại.
                kwargs["multipart"] = _to_curl_mime(data, files)
            elif files and _handles:
                for fh in _handles:
                    fh.seek(0)
            try:
                resp = _do_request(method, url, kwargs)
            except requests.RequestException as e2:
                raise requests.RequestException(f"{e} (đã thử cả socks5h: {e2})") from e2
            print("  socks5h chạy được — nên đổi giao thức proxy của Page thành socks5h để lần sau khỏi thử lại.")
            return resp
    finally:
        for fh in _handles:
            try:
                fh.close()
            except OSError:
                pass


def fb_error_text(resp) -> str:
    """Trích message + code thật của Facebook từ response."""
    try:
        data = resp.json()
        err = data.get("error", {})
        text = (f"code={err.get('code')} subcode={err.get('error_subcode')} "
                f"type={err.get('type')} | {err.get('message')}")
        if err.get("fbtrace_id"):
            # fbtrace để đối chiếu khi cần hỏi Facebook/app support.
            text += f" | fbtrace={err.get('fbtrace_id')}"
        return text
    except Exception:
        return resp.text[:500]


# Mã lỗi CHÍNH của Facebook = token/hội thoại đã chết (không phải lỗi mạng,
# cũng không phải lỗi tham số): 190 token hỏng/hết hạn, 102 hết phiên,
# 200 thiếu quyền, 10 thiếu quyền trên đối tượng, 463/467 hết hạn token,
# 803 không tìm thấy đối tượng (Page bị gỡ khỏi via).
AUTH_ERROR_CODES = (10, 102, 190, 200, 463, 467, 803)


def is_auth_error(text: str) -> bool:
    """Lỗi này có phải do token/hội thoại chết không (đáng thử lại bằng
    token Page khác, KHÔNG đáng thử lại y nguyên)."""
    m = (text or "").lower()
    return re.search(r"(?<![a-z])code=(10|102|190|200|463|467|803)(?![0-9])",
                     m) is not None


def describe_error(text: str) -> str:
    """1 câu tiếng Việt cho mấy lỗi hay gặp, để log đọc là hiểu."""
    m = re.search(r"(?<![a-z])code=(\d+)(?![0-9])", (text or "").lower())
    code = int(m.group(1)) if m else None
    if code == 1:
        return ("Facebook từ chối cả request, KHÔNG phải token: thường do "
                "thiếu/sai tham số, sai endpoint, hoặc body multipart hỏng")
    if code in AUTH_ERROR_CODES:
        return "token/hội thoại của via đã chết hoặc không còn quyền trên Page"
    if code in (4, 17, 32, 613, 80004):
        return "Facebook giới hạn tốc độ — để một lúc rồi chạy lại"
    return ""


NO_FIELD_WHY = ("Token sống nhưng Facebook không trả trường 'category' cho loại "
               "token này")


def _unknown_field(text) -> bool:
    """Lỗi code=100 'Tried accessing nonexisting field' — token KHÔNG chết,
    chỉ là loại token đó không có trường mình hỏi."""
    low = str(text or "").lower()
    return "nonexisting field" in low or ("code=100" in low and "field" in low)


def me_info(token: str, cookies: str, proxies, retries: int = 0):
    """GET /me kèm 'category' để biết token Page hay token user.

    Lỗi thật với token EAAG của tài khoản: hỏi 'category' bị trả code=100
    "Tried accessing nonexisting field (category)". Tool cũ coi đó là token
    chết -> via sống cũng bị loại, quét ra 0 Page. Hỏi lại chỉ id,name rồi
    mới phán, và đánh dấu để chỗ gọi biết "không có trường category" chứ
    không phải "không có quyền".
    Trả về (ok, data)."""
    ok, data = api_get("/me", token, cookies, proxies,
                       {"fields": "id,name,category"}, retries=retries)
    if not ok and _unknown_field(data):
        ok, data = api_get("/me", token, cookies, proxies,
                           {"fields": "id,name"}, retries=retries)
        if ok and isinstance(data, dict):
            data["_no_category"] = True
    return ok, data


def probe_token(token: str, cookies: str, proxies):
    """Token này là token Page hay token user? Trả về
    (kind, {id, name} | None, error). kind: 'page' | 'user' | None."""
    ok, data = me_info(token, cookies, proxies, retries=0)
    if not ok:
        return None, None, data
    if data.get("category"):
        return "page", {"id": str(data.get("id") or ""),
                        "name": data.get("name") or ""}, None
    return "user", {"id": str(data.get("id") or ""),
                    "name": data.get("name") or ""}, None


def fetch_accounts(token: str, cookies: str, proxies, max_pages: int = 10):
    """Liệt kê MỌI Page mà token này quản lý: [(page_id, name, page_token)].

    Chỉ dùng cho token USER (token Page gọi /me/accounts sẽ lỗi). Trả về
    (list, error). Có phân trang tới hết."""
    out, params, seen = [], {"fields": "id,name,access_token", "limit": 100}, set()
    for _ in range(max_pages):
        ok, data = api_get("/me/accounts", token, cookies, proxies, params,
                           retries=0)
        if not ok:
            return out, data
        for p in data.get("data", []):
            pid = str(p.get("id") or "")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            out.append((pid, p.get("name") or "", p.get("access_token") or ""))
        next_url = ((data.get("paging") or {}).get("next") or "")
        m = re.search(r"[?&]after=([^&]+)", next_url)
        if not m:
            break
        params = dict(params)
        params["after"] = m.group(1)
    return out, None


def _is_rate_limit(text: str) -> bool:
    """Nhận biết lỗi giới hạn tốc độ của Facebook để retry sau.
    (Cùng cách nhận biết như fb_page_tool.py.)
    code=4/17/613/80004 phải là code CHÍNH của lỗi, không phải subcode:
    "subcode=452" (hết phiên EAAB) chứa chuỗi "code=4" nhưng retry
    cũng vô ích, nên chỉ khớp khi "code=" không nằm trong từ khác
    và số code không phải đầu của số dài hơn."""
    m = (text or "").lower()
    if ("429" in m or "rate" in m or "throttl" in m or "too many" in m):
        return True
    return re.search(r"(?<![a-z])code=(4|17|613|80004)(?![0-9])",
                     m) is not None


def _is_retryable_fb_error(status, err_text: str) -> bool:
    """Lỗi có response có đáng thử lại không: 429/5xx hoặc lỗi
    rate-limit của Facebook. Lỗi khác (token sai, không có quyền,
    bài không tồn tại...) thì thử lại cũng lỗi như cũ."""
    return (status in (429, 500, 502, 503, 504)
            or _is_rate_limit(err_text))


def api_get(path: str, token: str, cookies: str, proxies, params: dict | None = None,
            retries: int | None = None):
    """GET 1 endpoint Graph API. Trả về (ok, data_dict | error_text).
    Lỗi thoáng qua (lỗi mạng, 429/5xx, rate-limit của Facebook) thì tự
    thử lại tối đa len(FB_RETRY_BACKOFFS) lần, nghỉ theo FB_RETRY_BACKOFFS;
    lỗi khác trả về ngay, không retry vô ích.
    retries=0: không thử lại (dùng khi quét via — proxy chết thì bỏ qua
    luôn cho nhanh, đừng treo 50 giây mỗi via)."""
    params = dict(params or {})
    params["access_token"] = token
    last_err = None
    tries = len(FB_RETRY_BACKOFFS) if retries is None else max(0, int(retries))
    for attempt in range(tries + 1):
        try:
            resp = _fb_request("GET", f"{BASE_URL}{path}", params=params, timeout=30,
                               cookies=cookies, proxies=proxies)
        except requests.RequestException as e:
            last_err = f"network error: {e}"
            retry = True
        else:
            if resp.status_code == 200:
                return True, resp.json()
            last_err = (f"GET {path} → HTTP {resp.status_code} - "
                        f"{fb_error_text(resp)}")
            retry = _is_retryable_fb_error(resp.status_code, last_err)
        if not retry or attempt >= tries:
            return False, last_err
        wait = FB_RETRY_BACKOFFS[attempt]
        print(f"  [retry] GET {path} lỗi thoáng qua, thử lại sau {wait}s "
              f"({last_err[:150]})")
        time.sleep(wait)
    return False, last_err


def api_post(path: str, token: str, cookies: str, proxies, data: dict | None = None,
             files=None, timeout: int = 60):
    """POST 1 endpoint Graph API. Trả về (ok, data_dict | error_text).
    Bool phải đổi thành "true"/"false" vì form-encode True/False của
    Python ra "True"/"False" thì Facebook hiểu sai (vd: published=False
    mà thành "False" thì vẫn là đăng ngay).
    Retry như api_get. Lưu ý: retry sau lỗi MẠNG có rủi ro nhỏ là
    Facebook đã nhận request đầu nhưng response bị mất — lần thử lại
    có thể tạo trùng (vd 2 bài giống nhau). Lỗi có response
    (429/5xx/rate-limit) thì chắc chắn Facebook đã từ chối nên thử
    lại an toàn."""
    payload = {"access_token": token}
    for key, value in (data or {}).items():
        if isinstance(value, (dict, list)):
            payload[key] = json.dumps(value)
        elif value is True:
            payload[key] = "true"
        elif value is False:
            payload[key] = "false"
        else:
            payload[key] = value
    last_err = None
    for attempt in range(len(FB_RETRY_BACKOFFS) + 1):
        try:
            resp = _fb_request("POST", f"{BASE_URL}{path}", data=payload, timeout=timeout,
                               cookies=cookies, proxies=proxies, files=files)
        except requests.RequestException as e:
            last_err = f"network error: {e}"
            retry = True
        else:
            if resp.status_code == 200:
                return True, resp.json()
            last_err = (f"POST {path} → HTTP {resp.status_code} - "
                        f"{fb_error_text(resp)}")
            retry = _is_retryable_fb_error(resp.status_code, last_err)
        if not retry or attempt >= len(FB_RETRY_BACKOFFS):
            return False, last_err
        wait = FB_RETRY_BACKOFFS[attempt]
        print(f"  [retry] POST {path} lỗi thoáng qua, thử lại sau {wait}s "
              f"({last_err[:150]})")
        time.sleep(wait)
    return False, last_err


# ---------------------------------------------------------------------------
# CHẨN ĐOÁN TOKEN: "token chết" chỉ là triệu chứng — code=190 là câu chung,
# subcode mới nói CHẾT VÌ GÌ (via bị checkpoint / via đổi mật khẩu / via gỡ
# app / token hết hạn / sai loại token). Mỗi lý do có cách cứu khác nhau, nên
# tool phải đọc subcode rồi in ra lý do thật.
# ---------------------------------------------------------------------------

SUBCODE_REASONS = {
    458: ("APP_REMOVED", "via đã gỡ quyền của app (hoặc app bị Facebook gỡ)",
          "Via này không cấp lại được token nữa. Dán via khác hoặc dán thẳng token Page mới."),
    459: ("USER_CHECKPOINT", "via đang bị checkpoint (Facebook tạm khoá tài khoản)",
          "Token Page sinh ra từ via này chết theo. Gỡ checkpoint: mở trình duyệt thật "
          "qua ĐÚNG proxy của via → đăng nhập www.facebook.com → làm theo hướng dẫn của "
          "Facebook (xác minh SĐT/giấy tờ) → xong thì lấy lại token. Trong lúc bị checkpoint "
          "via không đọc được danh sách Page nên quét sẽ ra rỗng — nhưng token Page đã lưu "
          "trong tool vẫn có thể còn sống: bấm \"Thử token\" ở từng Page để kiểm tra."),
    460: ("PASSWORD_CHANGED", "via vừa đổi mật khẩu/mật khẩu bị reset → mọi token cũ chết",
          "Đăng nhập lại via rồi lấy token mới."),
    463: ("EXPIRED", "token đã hết hạn", "Lấy token mới cho Page."),
    464: ("UNCONFIRMED", "via chưa xác minh tài khoản (email/số điện thoại)",
          "Xác minh via rồi lấy lại token."),
    467: ("INVALID", "token bị vô hiệu — phiên đăng nhập đã bị thu hồi",
          "Đăng nhập lại via rồi lấy token mới."),
    483: ("PAGE_CHECKPOINT", "Page đang bị checkpoint", "Xử lý checkpoint của Page rồi kiểm tra lại."),
    492: ("WRONG_USER", "token của tài khoản khác / dùng sai loại token",
          "Kiểm tra lại token có đúng via quản lý Page này không."),
}

CODE1_WHY = ("Facebook từ chối thẳng token này (code=1 “Invalid request.”, không kèm "
             "subcode). Đây KHÔNG phải lỗi thiếu quyền Page, và cũng KHÔNG có nghĩa là "
             "via không quản lý Page nào — code=1 là mức chặn trên cùng: Facebook đã vô "
             "hiệu hoá hẳn token (via bị checkpoint, tài khoản bị hạn chế, hoặc token bị "
             "thu hồi). Token ở trạng thái này gọi endpoint nào cũng ra code=1.")
CODE1_FIX = ("Mở via bằng trình duyệt thật trên ĐÚNG proxy cũ để xem via đang bị gì: "
             "nếu là checkpoint thì gỡ (thường phải xác minh số điện thoại/giấy tờ), "
             "xong đăng nhập lại và lấy token mới. Không gỡ được checkpoint thì via này "
             "coi như hết, phải thêm via khác — còn token Page cũ thì vẫn dùng được nếu "
             "Page chưa bị gì (bấm “Thử token” ở từng Page).")

NO_PERM_WHY = ("token này là token của via (user token), nhưng via đã mất quyền "
               "pages_show_list nên Facebook không cho xem via đang quản lý Page nào "
               "→ không lấy lại được token Page từ via này")
NO_PERM_FIX = ("Via này hết cứu: Facebook đã thu hồi quyền của app trên via đó. "
               "Cần via khác còn quyền (bấm Quét via để biết via nào còn), hoặc dán "
               "thẳng token Page mới (token Page thật thì không chết theo via).")


def _subcode_of(text: str):
    m = re.search(r"subcode[\"']?\s*[:=]\s*(\d+)", text or "", re.I)
    return int(m.group(1)) if m else None


def classify_token_error(text: str) -> dict:
    """Lỗi Facebook -> {state, why, fix, subcode}. state dùng cho máy,
    why/fix là câu tiếng Việt in thẳng cho người dùng đọc."""
    t = (text or "").strip()
    low = t.lower()
    sub = _subcode_of(t)
    if not t:
        return {"state": "UNKNOWN", "why": "không rõ lỗi", "fix": "", "subcode": None}
    if ("must be granted before impersonating" in low
            or "pages_show_list" in low
            or "pages_read_engagement" in low
            or re.search(r"permission\(s\) must be granted", low)):
        return {"state": "NO_PERMISSION", "why": NO_PERM_WHY,
                "fix": NO_PERM_FIX, "subcode": sub}
    if sub in SUBCODE_REASONS:
        state, why, fix = SUBCODE_REASONS[sub]
        return {"state": state, "why": why, "fix": fix, "subcode": sub}
    if "checkpoint" in low:
        return {"state": "USER_CHECKPOINT", "why": SUBCODE_REASONS[459][1],
                "fix": SUBCODE_REASONS[459][2], "subcode": sub}
    if "password" in low and ("chang" in low or "reset" in low):
        return {"state": "PASSWORD_CHANGED", "why": SUBCODE_REASONS[460][1],
                "fix": SUBCODE_REASONS[460][2], "subcode": sub}
    if "session has expired" in low or "session is invalid" in low or "invalid oauth" in low:
        return {"state": "INVALID", "why": SUBCODE_REASONS[467][1],
                "fix": SUBCODE_REASONS[467][2], "subcode": sub}
    # code=1 phải xét TRƯỚC nhánh "OAuthException" chung ở cuối: code=1 cũng
    # mang type=OAuthException nên trước đây bị gán nhầm thành "token chết
    # (code 190)" — sai cả mã lẫn cách xử lý.
    if re.search(r"(?<![a-z0-9])code[\"']?\s*[:=]\s*1(?![0-9])", low):
        return {"state": "TOKEN_REVOKED", "why": CODE1_WHY,
                "fix": CODE1_FIX, "subcode": sub}
    if _is_rate_limit(t):
        return {"state": "RATE_LIMIT", "why": "Facebook giới hạn tốc độ (không phải token chết)",
                "fix": "Để 10-30 phút rồi chạy lại.", "subcode": sub}
    if re.search(r"(timed out|timeout|connection|proxy|tunnel|refused|name resolution|"
                 r"ssl|network|không kết nối)", low):
        return {"state": "NETWORK", "why": "lỗi mạng/proxy (không phải token chết)",
                "fix": "Kiểm tra proxy của Page/via rồi chạy lại.", "subcode": sub}
    if re.search(r"code[\"']?\s*[:=]\s*190", low) or "oauthexception" in low:
        return {"state": "TOKEN_DEAD", "why": "Facebook báo token không dùng được (không kèm subcode nói chết vì gì)",
                "fix": "Lấy token mới cho Page.", "subcode": sub}
    return {"state": "UNKNOWN", "why": "lỗi khác của Facebook", "fix": "",
            "subcode": sub, "raw": t[:300]}


def _short(err: str, n: int = 160) -> str:
    return re.sub(r"\s+", " ", (err or "")).strip()[:n]


def check_session(cookies: str, proxies=None):
    """Kiểm tra phiên WEB của via bằng cookie (không cần token).

    Mục đích: khi token trả code=1 / 190, phải biết via CHẾT vì gì — bị
    checkpoint, bị đăng xuất, hay phiên vẫn sống mà chỉ token bị vô hiệu.
    Chỉ 1 request GET tới facebook.com, KHÔNG theo redirect, KHÔNG gửi form,
    nên không làm via bị nặng thêm.

    Trả về (state, why):
      ALIVE      — phiên còn sống, chỉ token bị vô hiệu
      CHECKPOINT — đang bị bắt xác minh
      LOGIN      — phiên đã chết (bị đẩy về trang đăng nhập)
      ""         — không có cookie để kiểm tra
      ERROR      — không kiểm tra được (mạng/proxy)
    """
    cookies = (cookies or "").strip()
    if not cookies:
        return "", ""
    headers = {
        "User-Agent": BROWSER_HEADERS["User-Agent"],
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cookie": cookies,
    }
    try:
        resp = requests.get("https://www.facebook.com/", headers=headers, timeout=25,
                            allow_redirects=False, proxies=proxies or None)
    except requests.RequestException as e:
        return "ERROR", f"không kiểm tra được phiên web ({_short(str(e), 100)})"
    loc = (resp.headers.get("location") or "").lower()
    if "/checkpoint" in loc:
        return "CHECKPOINT", ("phiên web của via ĐANG BỊ CHECKPOINT — Facebook bắt xác "
                              "minh tài khoản, nên token sinh từ via này cũng bị vô hiệu")
    if "login" in loc:
        return "LOGIN", "phiên web đã chết (Facebook đẩy về trang đăng nhập)"
    if resp.status_code in (200, 302):
        return "ALIVE", ("phiên web vẫn sống (cookie còn dùng được) — chỉ riêng token bị "
                         "Facebook vô hiệu, lấy token mới là dùng lại được")
    return "ERROR", f"phản hồi lạ từ Facebook (HTTP {resp.status_code})"


PAGE_FIELDS = "id,name,access_token"
BM_EDGES = ("owned_pages", "client_pages", "assigned_pages")

BM_WHY = ("Page nằm trong Business Manager (BM) KHÔNG hiện ở /me/accounts — "
          "/me/accounts chỉ trả Page mà via có vai trò trực tiếp. Page của BM "
          "phải đi qua /{business_id}/owned_pages hoặc /{business_id}/client_pages, "
          "mà cửa đó cần quyền business_management trên token. Token lấy từ phiên "
          "web (EAAG…/EAAU…) thường chỉ có quyền cơ bản nên không thấy BM nào.")

BM_FIX = ("Chọn 1 trong 3 cách: (1) Vào BM → Cài đặt doanh nghiệp → Người dùng → "
          "chọn via → Pages → gán Page đó cho via (quyền quản lý Page). Gán xong "
          "via có vai trò trực tiếp trên Page nên tool đọc được token qua "
          "/{page_id}?fields=access_token. (2) Dùng token cấp từ app riêng có đủ "
          "quyền business_management + pages_show_list (thêm via làm tester của app "
          "rồi đăng nhập app để cấp quyền) — token đó quét được BM. (3) Mở Page "
          "bằng trình duyệt thật trên đúng via, lấy token Page rồi dán thẳng vào "
          "tool — token Page không chết theo via.")


def explain_no_pages(errors, routes_ok):
    """Không quét được Page nào -> (state, why, fix) nói đúng chỗ tắc.
    Phân biệt: token thiếu quyền (pages_show_list / business_management)
    với lỗi mạng / token chết."""
    err_texts = [e for _lbl, e in (errors or []) if e]
    if not err_texts:
        return ("NO_PAGES", "via còn sống nhưng không cửa nào trả về Page nào",
                "Kiểm tra via có vai trò trên Page đó không.")
    states = [classify_token_error(e)["state"] for e in err_texts]
    if any(s == "NO_PERMISSION" for s in states):
        return ("NO_PERMISSION", BM_WHY, BM_FIX)
    if all(s in ("NETWORK", "RATE_LIMIT") for s in states):
        info = classify_token_error(err_texts[0])
        return (info["state"], info["why"], info["fix"])
    info = classify_token_error(err_texts[0])
    return (info["state"] if info["state"] != "UNKNOWN" else "NO_PAGES",
            info["why"], info.get("fix") or "Cần ít nhất 1 via có quyền trên Page đó.")


def collect_pages(user_token: str, cookies: str, proxies, max_pages: int = 10,
                  log: list | None = None, page_ids=None):
    """Gom MỌI Page mà via này quản lý, thử hết các cửa của Graph API vì mỗi
    via mất quyền một kiểu khác nhau:

      1. /me/accounts                       (cần pages_show_list)
      2. /me/businesses -> /{bm}/owned_pages | client_pages | assigned_pages
                                            (cần business_management)
      3. /me/businesses rỗng → dò ngược BM từ chính các Page đang có trong
         tool (/{page_id}?fields=business) rồi mới lấy owned_pages/client_pages.
      4. Page tìm thấy nhưng không kèm token → đọc thẳng
         /{page_id}?fields=access_token.

    page_ids: ID các Page đang có trong tool, dùng cho bước 3.
    Trả về (pages, routes_ok, errors) với pages = [(page_id, name, token)]."""
    out_map, order, routes_ok, errors = {}, [], [], []
    bm_ids, no_token = [], []
    log = log if log is not None else []

    def _remember(pid, name, tok):
        row = out_map.get(pid)
        if row is None:
            out_map[pid] = [name or "", tok or ""]
            order.append(pid)
            if not tok:
                no_token.append(pid)
        else:
            if name and not row[0]:
                row[0] = name
            if tok and not row[1]:
                row[1] = tok
                if pid in no_token:
                    no_token.remove(pid)

    def _take(label, path, params):
        ok, data = api_get(path, user_token, cookies, proxies, params, retries=0)
        if not ok:
            errors.append((label, _short(data)))
            return 0
        n = 0
        for p in (data.get("data") or []):
            pid = str(p.get("id") or "").strip()
            if not pid:
                continue
            _remember(pid, p.get("name") or "", p.get("access_token") or "")
            n += 1
        routes_ok.append(label)
        log.append(f"{label}: {n} Page")
        return n

    # 1. Page mà via có vai trò trực tiếp
    _take("/me/accounts", "/me/accounts", {"fields": PAGE_FIELDS, "limit": 100})

    # 2. Business Manager
    ok, bm = api_get("/me/businesses", user_token, cookies, proxies,
                     {"fields": "id,name", "limit": max_pages}, retries=0)
    if ok:
        for b in (bm.get("data") or [])[:max_pages]:
            bid = str(b.get("id") or "").strip()
            if bid and bid not in bm_ids:
                bm_ids.append(bid)
    else:
        errors.append(("/me/businesses", _short(bm)))

    # 3. Không thấy BM nào + chưa lấy được token cho mọi Page -> dò BM từ
    # chính Page trong tool (chỉ khi cần, đỡ gọi thừa lên via).
    need_bm = (not out_map) or bool(no_token)
    if not bm_ids and page_ids and need_bm:
        for pid in [str(x).strip() for x in page_ids if str(x).strip()][:20]:
            ok2, d2 = api_get(f"/{pid}", user_token, cookies, proxies,
                              {"fields": "id,name,business{id,name}"}, retries=0)
            if not ok2:
                errors.append((f"{pid}?fields=business", _short(d2)))
                continue
            bid = str(((d2.get("business") or {}) or {}).get("id") or "").strip()
            if bid and bid not in bm_ids:
                bm_ids.append(bid)
                log.append(f"dò được BM {bid} từ Page {pid}")
            _remember(pid, d2.get("name") or "", "")

    for bid in bm_ids:
        for edge in BM_EDGES:
            _take(f"BM {bid}/{edge}", f"/{bid}/{edge}",
                  {"fields": PAGE_FIELDS, "limit": 100})

    # 4. Page thấy rồi mà thiếu token -> đọc token trực tiếp của Page
    if no_token:
        fixed = {}
        for pid in no_token[:50]:
            ok3, d3 = api_get(f"/{pid}", user_token, cookies, proxies,
                              {"fields": "id,name,access_token"}, retries=0)
            if ok3 and d3.get("access_token"):
                fixed[pid] = d3["access_token"]
        for pid, tok in fixed.items():
            out_map[pid][1] = tok

    # 5. Không cửa nào liệt kê được Page, nhưng via có thể có vai trò trực
    # tiếp trên Page trong tool -> đọc thẳng token của từng Page đó (không
    # cần pages_show_list / business_management).
    if page_ids and not any(row[1] for row in out_map.values()):
        for pid in [str(x).strip() for x in page_ids if str(x).strip()][:50]:
            if out_map.get(pid, ["", ""])[1]:
                continue
            ok4, d4 = api_get(f"/{pid}", user_token, cookies, proxies,
                              {"fields": "id,name,access_token"}, retries=0)
            if ok4 and d4.get("access_token"):
                _remember(pid, d4.get("name") or "", d4["access_token"])

    return ([(pid, out_map[pid][0], out_map[pid][1]) for pid in order],
            routes_ok, errors)


def recover_page_token(user_token: str, cookies: str, proxies, page_id: str):
    """Lấy lại token cho ĐÚNG 1 Page. Trả về (token, name, route, note) —
    token=None thì note là câu giải thích vì sao không cứu được."""
    pid = str(page_id).strip()
    pages, routes_ok, errors = collect_pages(user_token, cookies, proxies,
                                             log=[], page_ids=[pid])
    for p_id, p_name, p_tok in pages:
        if p_id == pid and p_tok:
            return p_tok, p_name, "/me/accounts hoặc BM", ""
    # Cửa riêng cho 1 Page: đôi khi /me/accounts chết nhưng đọc thẳng Page thì được
    ok, data = api_get(f"/{pid}", user_token, cookies, proxies,
                       {"fields": "id,name,access_token"}, retries=0)
    if ok and data.get("access_token"):
        return data["access_token"], data.get("name") or "", f"/{pid}?fields=access_token", ""
    if not ok:
        errors.append((f"/{pid}?fields=access_token", _short(data)))

    # Không cứu được -> giải thích bằng lý do thật
    state, why, fix = explain_no_pages(errors, routes_ok)
    note = f"Không lấy lại được token Page {pid}."
    if state != "NO_PAGES":
        note += f" Lý do: {why.rstrip('.')}."
    if fix:
        note += f" Cách xử lý: {fix}"
    if len(errors) > 1:
        note += " (Đã thử: " + "; ".join(f"{lbl} → {e or 'không có Page này'}"
                                         for lbl, e in errors[:4]) + ")"
    return None, "", "", note


def token_health(page_id: str, token: str, cookies: str, proxies, deep: bool = True):
    """Kiểm tra 1 Page: token còn sống không, là token Page hay token via,
    nếu chết thì vì sao. Trả về dict:
      {state, kind, why, fix, subcode, page_name, can_recover, route, note}
    state: OK | PAGE_TOKEN | USER_TOKEN_OK | DEAD | NO_PERMISSION | WRONG_PAGE | EMPTY
    """
    pid = str(page_id or "").strip()
    tok = (token or "").strip()
    out = {"state": "EMPTY", "kind": "", "why": "Page chưa có token",
           "fix": "Dán token vào Page (hoặc bấm Lấy lại token).", "subcode": None,
           "page_name": "", "can_recover": False, "route": "", "note": ""}
    if not tok:
        return out
    ok, me = me_info(tok, cookies, proxies, retries=0)
    if not ok:
        info = classify_token_error(me)
        if (info["state"] == "TOKEN_REVOKED" and not (cookies or "").strip()):
            # Token web gắn với phiên đăng nhập: thiếu cookie thì Facebook trả
            # code=1 "Invalid request" — trông y như token bị thu hồi. Phải
            # nói rõ để bạn không tưởng via chết.
            info = dict(info, why="Page (hoặc via) chưa có COOKIE nên Facebook "
                                  "từ chối token bằng code=1 — chưa kết luận "
                                  "được token sống hay chết.",
                        fix="Thêm via kèm cookie (dòng via: tên|token|cookie), "
                            "rồi bấm Thử token lại.")
        if info["state"] in ("NETWORK", "RATE_LIMIT"):
            out.update(state="UNSURE", why=info["why"], fix=info["fix"],
                       subcode=info["subcode"], note=_short(me, 240))
            return out
        out.update(state=("NO_PERMISSION" if info["state"] == "NO_PERMISSION" else "DEAD"),
                   why=info["why"], fix=info["fix"], subcode=info["subcode"],
                   note=_short(me, 240))
        return out
    me_id = str(me.get("id") or "")
    if me.get("category"):
        out.update(kind="page", page_name=me.get("name") or "")
        if me_id != pid:
            out.update(state="WRONG_PAGE",
                       why=f"token này là token Page {me_id} ({me.get('name')}), không phải Page {pid}",
                       fix="Dán đúng token của Page này.")
            return out
        out.update(state="OK", why="token Page còn sống",
                   fix="Không cần làm gì.")
        return out
    # token của via (user token)
    out.update(kind="user", page_name=me.get("name") or "")
    if not deep:
        out.update(state="USER_TOKEN_OK", why="token via còn sống",
                   fix="Bấm Lấy lại token để đổi sang token Page vĩnh viễn.")
        return out
    tok2, name, route, note = recover_page_token(tok, cookies, proxies, pid)
    if tok2:
        out.update(state="USER_TOKEN_OK", kind="user",
                   why="token via còn sống nhưng đây là token VIA, không phải token Page",
                   fix="Bấm Lấy lại token: tool đổi sang token Page thật (token Page không chết theo via).",
                   can_recover=True, route=route, page_name=name or out["page_name"])
    else:
        no_scope = ("business_management" in note or "pages_show_list" in note
                    or "BM (" in note)
        out.update(state=("NO_PERMISSION" if no_scope else "DEAD"),
                   why=("via còn sống nhưng token thiếu quyền đọc Page (Page thuộc BM)"
                        if no_scope else
                        "via này không cấp lại được token cho Page (xem chi tiết)"),
                   fix=(BM_FIX if no_scope else NO_PERM_FIX), note=note)
    return out


def account_page_tokens(token: str, cookies: str, proxies, page_id: str):
    """Giữ tên cũ cho chỗ khác gọi: (token, name) | (None, lỗi)."""
    tok, name, _route, note = recover_page_token(token, cookies, proxies, page_id)
    if tok:
        return (tok, name), None
    return None, note or "không lấy được token Page"


def fetch_page_token(user_token: str, cookies: str, proxies, page_id: str):
    """Lấy Page access token. Token của Page có thể là:
      - token Page (vĩnh viễn): dùng luôn, không cần /me/accounts;
      - token user (EAAB + cookie): lấy Page token qua nhiều cửa (xem
        recover_page_token) chứ không chỉ /me/accounts.
    Phân biệt bằng /me: token Page trả về id của chính Page đó (kèm
    category), token user trả về id của user.
    Trả về ((token, name) | None, error)."""
    ok, me = me_info(user_token, cookies, proxies)
    if ok:
        if str(me.get("id")) == str(page_id):
            return (user_token, me.get("name")), None
        if me.get("category"):
            return None, (f"token này là token Page của Page "
                          f"{me.get('id')} ({me.get('name')}), không phải "
                          f"Page {page_id} đã nhập. Kiểm tra lại token.")
    else:
        info = classify_token_error(me)
        if info["state"] in ("NETWORK", "RATE_LIMIT"):
            return None, me
    return account_page_tokens(user_token, cookies, proxies, page_id)


def check_page_proxies(pages):
    """Kiểm tra token+proxy của các Page có gán proxy (Page không có proxy
    thì bỏ qua, không có gì để kiểm). Trả về list {"id","name","proxy","ok",
    "error"}. Lỗi trả về có thể do proxy chết HOẶC token sai — xem chữ lỗi
    để biết là lỗi gì."""
    out = []
    for page in pages:
        if not (page.get("proxy") or "").strip():
            continue
        proxies = build_proxies(page["proxy"], page["protocol"])
        _result, err = fetch_page_token(page["token"], page["cookies"], proxies,
                                        page["page_id"])
        out.append({"id": page["id"], "name": page["name"], "proxy": page["proxy"],
                    "ok": err is None, "error": err})
    return out


def delete_fb_object(object_id, page_token, cookies, proxies):
    """XOÁ HẲN 1 bài/video của Page (đã đăng hoặc đang hẹn giờ), không
    khôi phục được. Trả về (ok, error | None). Không tự thử lại: người
    dùng bấm lại nếu lỗi."""
    try:
        resp = _fb_request("DELETE", f"{BASE_URL}/{object_id}",
                           params={"access_token": page_token}, timeout=30,
                           cookies=cookies, proxies=proxies)
        if resp.status_code == 200:
            body = resp.json()
            if body is True or (isinstance(body, dict)
                                and body.get("success", True)):
                return True, None
            return False, f"Facebook không xác nhận đã xóa: {str(body)[:200]}"
        err = f"HTTP {resp.status_code} - {fb_error_text(resp)}"
    except (requests.RequestException, ValueError) as e:
        err = f"lỗi mạng: {e}"
    return False, re.sub(r"access_token=[^&\s)'\"]+", "access_token=***", err)


def create_fb_video_post(page_id: str, page_token: str, message: str,
                         video_path: str, thumb_data: bytes | None,
                         scheduled_ts: int | None, cookies: str, proxies):
    """Đăng video (file local) lên Page kèm caption, hẹn giờ nếu có
    scheduled_ts. Dùng /{page}/videos (upload 1 lần, file lớn đọc thẳng
    từ đĩa). thumb_data: ảnh thumbnail tuỳ chọn. Trả về (video_id | None,
    error) — id này dùng để comment/sửa caption như id bài."""
    files = {"source": (os.path.basename(video_path), Path(video_path),
                        "video/mp4")}
    if thumb_data:
        files["thumb"] = ("thumb.jpg", thumb_data, "image/jpeg")
    data = {"description": message}
    if scheduled_ts is not None:
        data["published"] = False
        data["scheduled_publish_time"] = scheduled_ts
    ok, result = api_post(f"/{page_id}/videos", page_token, cookies, proxies,
                          data, files=files, timeout=3600)
    if not ok:
        return None, result
    return result.get("id") or result.get("video_id"), None


def create_fb_text_post(page_id: str, page_token: str, message: str,
                        scheduled_ts: int | None, cookies: str, proxies):
    """Đăng bài text thuần (status update, không media) lên Page, hẹn giờ
    nếu có scheduled_ts. Dùng /{page}/feed. Trả về (post_id | None, error)."""
    data = {"message": message}
    if scheduled_ts is not None:
        data["published"] = False
        data["scheduled_publish_time"] = scheduled_ts
    ok, result = api_post(f"/{page_id}/feed", page_token, cookies, proxies, data, timeout=60)
    if not ok:
        return None, result
    return result.get("id"), None


def fb_post_link(page_id: str, post_id: str, video: bool = False) -> str:
    """Link xem bài Facebook từ post id (dạng {page_id}_{post_id});
    video=True: post_id là id video."""
    if video:
        return f"https://www.facebook.com/{page_id}/videos/{post_id}"
    parts = (post_id or "").split("_")
    short = parts[1] if len(parts) == 2 else post_id
    return f"https://www.facebook.com/{page_id}/posts/{short}"
