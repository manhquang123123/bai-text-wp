"""Quét token via -> tìm lại token Page khi token của Page đã chết.

Ý tưởng: mỗi token user (via) đã dán ở tab Page — hoặc thêm tay ở tab Page —
có thể quản lý nhiều Page. Khi token của một Page chết, tool gọi
/me/accounts của từng via, khớp theo **ID Page** (KHÔNG khớp theo tên: tên
Page đổi được và trùng được, ID thì không) để lấy token Page mới, lưu lại
rồi đăng tiếp bằng token đó.

Kết quả quét được cache trong bảng via_cache (mặc định 6 giờ) để không gọi
/me/accounts liên tục — gọi dồn dập lên via dễ bị Facebook gắn cờ.
"""

import hashlib
import threading
import time

import fb_api
import webapp_db as db

CACHE_TTL = 6 * 3600        # (giây) kết quả quét dùng lại
MAX_VIAS_PER_HEAL = 25      # chặn quét quá nhiều via trong 1 lần chữa token

_scan_lock = threading.Lock()
_scan_state = {"running": False, "total": 0, "done": 0, "results": [],
               "pages": [], "applied": [], "unmanaged": [], "error": "",
               "stats": {"usable": 0, "dead": 0, "total": 0},
               "started_at": 0, "finished_at": 0}


def _stats(results):
    """Đếm via dùng được / không dùng được. Dùng để giao diện nói đúng:
    nếu 0 via dùng được thì KHÔNG được kết luận Page nào thuộc via nào."""
    usable = sum(1 for r in results if r.get("ok"))
    total = len(results)
    return {"usable": usable, "dead": total - usable, "total": total}


def _key(token):
    return hashlib.sha1((token or "").strip().encode("utf-8")).hexdigest()[:10]


def _short(token):
    t = (token or "").strip()
    return f"{t[:8]}…{t[-4:]}" if len(t) > 14 else (t or "(trống)")


def proxies_for(via):
    return fb_api.build_proxies(via["proxy"], via["protocol"]) if via["proxy"] else None


def pool():
    """Mọi via đang có trong tool: token khác nhau ở tab Page + via thêm tay.

    Mỗi phần tử: {key, label, token, cookies, proxy, protocol}."""
    items, seen = [], set()
    for p in db.list_pages():
        tok = (p["token"] or "").strip()
        if not tok or _key(tok) in seen:
            continue
        seen.add(_key(tok))
        items.append({"key": _key(tok),
                      "label": f"via của Page {p['name']}",
                      "token": tok,
                      "cookies": p["cookies"] or "",
                      "proxy": p["proxy"] or "",
                      "protocol": p["protocol"] or "http"})
    for v in db.list_vias():
        tok = (v["token"] or "").strip()
        if not tok or _key(tok) in seen:
            continue
        seen.add(_key(tok))
        items.append({"key": _key(tok),
                      "label": v["name"] or f"via #{v['id']}",
                      "token": tok,
                      "cookies": v["cookies"] or "",
                      "proxy": v["proxy"] or "",
                      "protocol": v["protocol"] or "http"})
    return items


def scan_one(via):
    """Quét 1 via. Trả về {key,label,token,ok,skip,error,pages[],state,why,fix}."""
    res = {"key": via["key"], "label": via["label"], "token": _short(via["token"]),
           "ok": False, "skip": "", "error": "", "pages": [],
           "state": "", "why": "", "fix": "", "kind": "", "account": "",
           "session": ""}
    proxies = proxies_for(via)
    kind, me, err = fb_api.probe_token(via["token"], via["cookies"], proxies)
    res["kind"] = kind or ""
    if me:
        res["account"] = me.get("name") or me.get("id") or ""
    if err:
        info = fb_api.classify_token_error(err)
        why = info["why"]
        # Token bị vô hiệu (code=1/190/checkpoint...) thì phải biết via chết vì
        # gì: dùng chính cookie của via kiểm tra phiên web. Không có bước này
        # thì tool chỉ nói "token chết" — người dùng không biết là via bị
        # checkpoint hay chỉ token bị thu hồi, và dễ hiểu sai thành "via không
        # quản lý Page nào".
        if info["state"] in ("TOKEN_REVOKED", "TOKEN_DEAD", "USER_CHECKPOINT",
                             "INVALID", "EXPIRED", "PASSWORD_CHANGED") \
                and (via.get("cookies") or "").strip():
            sess_state, sess_why = fb_api.check_session(via["cookies"], proxies)
            res["session"] = sess_state or ""
            if sess_state and sess_why:
                why = f"{why} · Kiểm tra phiên web: {sess_why}"
        res.update(error=err, state=info["state"], why=why, fix=info["fix"])
        return res
    if kind == "page":
        # Token Page không gọi được /me/accounts — bỏ qua, không phải lỗi.
        res.update(ok=True, state="PAGE_TOKEN",
                   skip="token Page (không có /me/accounts)")
        return res
    page_ids = [str(p["page_id"]) for p in db.list_pages()]
    pages, routes_ok, errors = fb_api.collect_pages(
        via["token"], via["cookies"], proxies, page_ids=page_ids)
    res["pages"] = [{"id": pid, "name": name, "token": tok}
                    for pid, name, tok in pages if tok]
    res["found"] = [{"id": pid, "name": name} for pid, name, tok in pages]
    res["routes"] = routes_ok
    if pages and not res["pages"]:
        # Thấy Page (thường là Page của BM) nhưng không cửa nào trả kèm token
        res.update(ok=False, state="BM_NO_TOKEN",
                   why=("thấy " + str(len(pages)) + " Page nhưng token via không đọc "
                        "được token Page — Page thuộc BM nên phải có quyền "
                        "business_management hoặc via phải được gán trực tiếp vào Page"),
                   fix=fb_api.BM_FIX,
                   error="via đọc được danh sách Page nhưng không lấy được access_token")
        return res
    if not pages:
        # Via còn sống nhưng không cửa nào liệt kê được Page -> thiếu quyền
        state, why, fix = fb_api.explain_no_pages(errors, routes_ok)
        main = errors[0][1] if errors else ""
        res.update(state=state, why=why, fix=fix,
                   error=main or "via này không thấy quản lý Page nào")
        return res
    res.update(ok=True, state="OK",
               why=f"via còn quyền, lấy được token {len(res['pages'])}/{len(pages)} Page",
               fix="")
    return res


def via_health(via):
    """Chỉ kiểm tra via còn sống / chết vì gì (không liệt kê Page)."""
    proxies = proxies_for(via)
    kind, me, err = fb_api.probe_token(via["token"], via["cookies"], proxies)
    out = {"key": via["key"], "label": via["label"], "kind": kind or "",
           "account": (me or {}).get("name") or "", "state": "OK",
           "why": "via còn sống", "fix": ""}
    if err:
        info = fb_api.classify_token_error(err)
        out.update(state=info["state"], why=info["why"], fix=info["fix"],
                   raw=fb_api._short(err, 200))
    elif kind == "page":
        out.update(state="PAGE_TOKEN", why="đây là token Page, không phải token via",
                   fix="Không dùng để quét Page được.")
    return out



def _save(results):
    """Ghi kết quả quét vào cache theo ID Page (giữ via đầu tiên tìm thấy)."""
    found = {}
    for r in results:
        for pg in r["pages"]:
            found.setdefault(pg["id"], []).append((r, pg))
    for pid, lst in found.items():
        r, pg = lst[0]
        db.cache_put(pid, pg["name"], pg["token"], r["key"], r["label"])
    return found


def _apply(results, items):
    """Áp token vừa quét vào Page ĐANG CÓ trong tool, khớp theo ID Page.

    Trước đây quét xong chỉ ghi vào cache, Page phải đợi tới lần chữa token
    kế tiếp mới được cập nhật — nên nhìn giao diện vẫn thấy như "quét không
    ăn". Giờ quét là Page có token mới ngay, hàng đợi chạy tiếp luôn."""
    by_key = {v["key"]: v for v in items}
    applied = []
    for r in results:
        if not r.get("ok"):
            continue
        via = by_key.get(r["key"]) or {}
        for pg in r.get("pages") or []:
            row = db.get_page_by_fb_id(pg["id"])
            if not row:
                continue
            fields = {}
            if (row["token"] or "").strip() != pg["token"]:
                fields["token"] = pg["token"]
            # Chỉ điền khi Page còn trống — không ghi đè proxy/cookie bạn đã
            # cố ý gán riêng cho Page.
            if not (row["cookies"] or "").strip() and via.get("cookies"):
                fields["cookies"] = via["cookies"]
            if not (row["proxy"] or "").strip() and via.get("proxy"):
                fields["proxy"] = via["proxy"]
                fields["protocol"] = via.get("protocol") or "http"
            if fields:
                db.update_page(row["id"], fields)
            was_dead = (row["token_state"] or "") == "dead"
            if was_dead:
                db.resume_page(row["id"])
            if fields or was_dead:
                applied.append({"id": str(pg["id"]),
                                "name": pg.get("name") or row["name"],
                                "old": (row["token"] or "")[:12],
                                "new": (pg["token"] or "")[:12],
                                "resumed": was_dead})
    return applied


def _unmanaged(found):
    """Page trong tool mà không via nào vừa quét thấy quản lý.
    (Không có nghĩa token đã chết — token Page vẫn có thể còn sống;
    chỉ nghĩa là quét via không tìm ra nguồn cấp lại.)"""
    ids = set(found)
    return [{"id": str(p["page_id"]), "name": p["name"]}
            for p in db.list_pages() if str(p["page_id"]) not in ids]


def scan_all(keys=None, save=True):
    """Quét (đồng bộ) các via trong pool. keys: lọc theo key via."""
    items = pool()
    if keys:
        want = set(keys)
        items = [v for v in items if v["key"] in want]
    results = [scan_one(v) for v in items]
    found = _save(results) if save else {}
    applied = _apply(results, items) if save else []
    return {
        "vias": results,
        "pages": [{"id": pid,
                   "name": lst[0][1]["name"],
                   "via_label": lst[0][0]["label"],
                   "via_key": lst[0][0]["key"],
                   "via_count": len(lst)}
                  for pid, lst in found.items()],
        "applied": applied,
        "unmanaged": _unmanaged(found),
        "stats": _stats(results),
    }


def start_scan(keys=None):
    """Quét ở luồng nền (giao diện gọi rồi hỏi tiến độ). False nếu đang quét."""
    if _scan_state["running"]:
        return False
    _scan_state.update(running=True, total=0, done=0, results=[], pages=[],
                       applied=[], unmanaged=[], error="",
                       stats={"usable": 0, "dead": 0, "total": 0},
                       started_at=int(time.time()), finished_at=0)

    def work():
        try:
            items = pool()
            if keys:
                want = set(keys)
                items = [v for v in items if v["key"] in want]
            _scan_state["total"] = len(items)
            results = []
            for via in items:
                results.append(scan_one(via))
                _scan_state["done"] = len(results)
            found = _save(results)
            _scan_state["results"] = results
            _scan_state["pages"] = [
                {"id": pid, "name": lst[0][1]["name"],
                 "via_label": lst[0][0]["label"], "via_key": lst[0][0]["key"],
                 "via_count": len(lst)} for pid, lst in found.items()]
            _scan_state["applied"] = _apply(results, items)
            _scan_state["unmanaged"] = _unmanaged(found)
            _scan_state["stats"] = _stats(results)
        except Exception as e:  # noqa: BLE001 - báo lên giao diện
            _scan_state["error"] = str(e)
        finally:
            _scan_state["running"] = False
            _scan_state["finished_at"] = int(time.time())

    threading.Thread(target=work, daemon=True, name="via-scan").start()
    return True


def scan_status():
    with _scan_lock:
        return dict(_scan_state)


def cached_token(page_id, old_token=""):
    """Token Page đã quét được (còn hạn cache), khác token cũ. None nếu không."""
    row = db.cache_get(str(page_id))
    if not row:
        return None
    if int(time.time()) - int(row.get("scanned_at") or 0) > CACHE_TTL:
        return None
    tok = (row.get("page_token") or "").strip()
    if not tok or tok == (old_token or "").strip():
        return None
    return row


def heal(page, force=False):
    """Tìm lại token cho 1 Page. Trả về (token | None, ghi chú).

    Thứ tự thử (rẻ trước, đắt sau):
      1. token đang lưu mà là token via còn sống -> đổi sang token Page thật
         (token Page KHÔNG chết theo via, đây là cách chữa bền nhất);
      2. cache kết quả quét còn hạn;
      3. quét các via khác trong tool.
    force=True: bỏ cache, quét lại từ đầu."""
    pid = str(page.get("page_id") or "").strip()
    if not pid:
        return None, "Page chưa có ID Page"
    old = (page.get("token") or "").strip()
    page_cookies = page.get("cookies") or ""
    page_proxies = (fb_api.build_proxies(page["proxy"], page["protocol"])
                    if (page.get("proxy") or "").strip() else None)

    if old and not force:
        tok, _name, route, _note = fb_api.recover_page_token(
            old, page_cookies, page_proxies, pid)
        if tok and tok != old:
            return tok, f"đổi token via -> token Page ({route})"

    if not force:
        row = cached_token(pid, old)
        if row:
            age = int(time.time()) - int(row.get("scanned_at") or 0)
            return row["page_token"], f"{row.get('via_label')} (quét {age // 60} phút trước)"

    items = [v for v in pool() if (v["token"] or "").strip() != old]
    # Via dùng cùng proxy với Page được thử trước (giữ nguyên IP của Page).
    items.sort(key=lambda v: 0 if (v["proxy"] or "") == (page.get("proxy") or "") else 1)
    tried, hit, dead_why = [], None, ""
    for via in items[:MAX_VIAS_PER_HEAL]:
        r = scan_one(via)
        if r["skip"]:
            continue
        if not r["ok"]:
            tried.append(f"{via['label']}: {r.get('why') or str(r['error'])[:70]}")
            if not dead_why and r.get("state") in ("USER_CHECKPOINT", "INVALID",
                                                   "EXPIRED", "NO_PERMISSION",
                                                   "TOKEN_REVOKED", "TOKEN_DEAD"):
                dead_why = r.get("why") or ""
            continue
        for pg in r["pages"]:
            db.cache_put(pg["id"], pg["name"], pg["token"], via["key"], via["label"])
        for pg in r["pages"]:
            if pg["id"] == pid and pg["token"] and pg["token"] != old:
                hit = (pg["token"], via)
                break
        if hit:
            break
    if hit:
        token, via = hit
        note = f"via {via['label']}"
        if (via["proxy"] or "") != (page.get("proxy") or ""):
            note += " (via này dùng proxy khác Page — nên gán cùng proxy cho khớp IP)"
        return token, note
    note = "không via nào còn cấp lại được token Page này"
    if dead_why:
        note += f" — via sống cũng chết kiểu: {dead_why}"
    if tried:
        note += " — " + "; ".join(tried[:3])
    if not items:
        note += " — trong tool chỉ có đúng token này, không có via dự phòng nào"
    return None, note
