"""Công cụ token Facebook: kiểm tra token, đổi token dài hạn (60 ngày),
đổi token tài khoản -> token Page vĩnh viễn. Không có chức năng xoá bài.
Mọi lời gọi đi qua fb_api nên dùng được cookie/proxy như phần đăng bài."""

import time
from datetime import datetime, timezone

import fb_api

KEY_PERMISSIONS = ("pages_show_list", "pages_read_engagement", "pages_manage_posts",
                   "pages_manage_engagement", "read_insights", "business_management")


class ToolError(ValueError):
    pass


def clean_token(s):
    """Bỏ khoảng trắng/ngoặc kép dính khi dán token."""
    return (s or "").strip().strip('"').strip("'").strip()


def _redact(text, *secrets):
    out = str(text)
    for s in secrets:
        if s and len(s) > 6:
            out = out.replace(s, "***")
    return out[:500]


def _get(path, token, cookies, proxies, params=None):
    return fb_api.api_get(path, token, cookies, proxies, params or {}, retries=1)


def fmt_expiry(expires_at):
    if not expires_at:
        return "không hết hạn (vĩnh viễn)"
    dt = datetime.fromtimestamp(expires_at, tz=timezone.utc)
    days = (dt - datetime.now(timezone.utc)).total_seconds() / 86400
    return f"{dt.strftime('%d/%m/%Y %H:%M')} UTC (còn khoảng {days:.1f} ngày)"


def debug_token(token, app_id, app_secret, cookies, proxies):
    """(info, error). expires_at = 0 nghĩa là không hết hạn."""
    ok, data = _get("/debug_token", f"{app_id}|{app_secret}", cookies, proxies, {"input_token": token})
    if not ok:
        return None, _redact(data, app_secret, token)
    return data.get("data") or {}, None


def _need_app(app_id, app_secret):
    if not app_id or not app_secret:
        raise ToolError("cần điền App ID và App Secret (Facebook Developers → App → Settings → Basic)")


def check(token, app_id, app_secret, cookies="", proxies=None):
    """Token là của ai, token Page hay token tài khoản, quyền, Page quản lý, hạn."""
    ok, me = fb_api.me_info(token, cookies, proxies)
    if not ok:
        return {"me": None, "me_error": _redact(me, token)}
    out = {"me": {"id": str(me.get("id") or ""), "name": me.get("name") or "",
                  "category": me.get("category") or ""},
           "is_page_token": bool(me.get("category"))}
    if not out["is_page_token"]:
        ok, perms = _get("/me/permissions", token, cookies, proxies)
        if ok:
            granted = {p["permission"] for p in perms.get("data", []) if p.get("status") == "granted"}
            out["permissions"] = {k: k in granted for k in KEY_PERMISSIONS}
        else:
            out["permissions_error"] = _redact(perms, token)
        out["pages"], out["pages_error"] = _pages(token, cookies, proxies)
    if app_id and app_secret:
        info, err = debug_token(token, app_id, app_secret, cookies, proxies)
        if err:
            out["debug_error"] = err
        else:
            app = info.get("application")
            out["debug"] = {"is_valid": bool(info.get("is_valid")),
                            "app": app.get("name") if isinstance(app, dict) else app,
                            "expires": fmt_expiry(info.get("expires_at")),
                            "never_expires": not info.get("expires_at")}
    return out


def _pages(token, cookies, proxies):
    """[{id, name, category, tasks, token}] mà token tài khoản quản lý."""
    pages, params = [], {"fields": "id,name,category,tasks,access_token", "limit": 100}
    for _ in range(10):
        ok, data = _get("/me/accounts", token, cookies, proxies, params)
        if not ok:
            return (pages or None), _redact(data, token)
        for p in data.get("data", []):
            pages.append({"id": str(p.get("id") or ""), "name": p.get("name") or "",
                          "category": p.get("category") or "", "tasks": p.get("tasks") or [],
                          "token": p.get("access_token") or ""})
        after = ((data.get("paging") or {}).get("cursors") or {}).get("after")
        if not (data.get("paging") or {}).get("next") or not after:
            break
        params = {**params, "after": after}
    return pages, None


def exchange_long(token, app_id, app_secret, cookies="", proxies=None):
    """Token ngắn hạn -> dài hạn (~60 ngày). Trả về (token mới, mô tả hạn)."""
    _need_app(app_id, app_secret)
    try:
        resp = fb_api._fb_request("GET", f"{fb_api.BASE_URL}/oauth/access_token", params={
            "grant_type": "fb_exchange_token", "client_id": app_id,
            "client_secret": app_secret, "fb_exchange_token": token},
            timeout=60, cookies=cookies, proxies=proxies)
        data = resp.json()
    except Exception as e:  # noqa: BLE001 - lỗi mạng/JSON
        raise ToolError("đổi token dài hạn lỗi: " + _redact(e, token, app_secret))
    if resp.status_code != 200 or "access_token" not in data:
        raise ToolError("đổi token dài hạn lỗi: " + _redact(fb_api.fb_error_text(resp), token, app_secret))
    new = data["access_token"]
    info, _err = debug_token(new, app_id, app_secret, cookies, proxies)
    expires = (info or {}).get("expires_at") or 0
    days = max(0, (expires - int(time.time())) // 86400) if expires else None
    return new, (fmt_expiry(expires) if expires else "không rõ hạn"), days


def exchange_pages(token, app_id, app_secret, cookies="", proxies=None):
    """Token tài khoản -> dài hạn -> token từng Page (token Page lấy từ token dài hạn thì
    không hết hạn). Trả về danh sách Page kèm token và hạn."""
    long_token, _expires, _days = exchange_long(token, app_id, app_secret, cookies, proxies)
    pages, err = _pages(long_token, cookies, proxies)
    if err and not pages:
        raise ToolError("/me/accounts lỗi: " + err)
    out = []
    for p in pages or []:
        info, derr = debug_token(p["token"], app_id, app_secret, cookies, proxies) if p["token"] else (None, "không có token")
        out.append({**p, "never_expires": (not (info or {}).get("expires_at")) if not derr else None,
                    "is_valid": bool((info or {}).get("is_valid")) if not derr else None,
                    "usable": "CREATE_CONTENT" in p["tasks"]})
    return out
