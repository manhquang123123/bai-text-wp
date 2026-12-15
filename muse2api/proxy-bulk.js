/* Proxy hàng loạt cho trang quản trị muse2api.
 * Dùng các API có sẵn của server: PATCH /admin/accounts/{id} {proxy}, POST /admin/accounts/{id}/proxy/test.
 * Phụ thuộc các hàm toàn cục của admin.html: api(), toast(), loadPool(), t() (nếu có). */
(function () {
  'use strict';
  const mount = document.getElementById('bulkProxyCard');
  if (!mount) return;
  const tr = (s) => (typeof t === 'function' ? t(String(s || '')) : String(s || ''));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const note = (msg, kind) => (typeof toast === 'function' ? toast(msg, kind) : alert(msg));

  mount.innerHTML = `
    <h3>🌐 Proxy hàng loạt <span class="tag">gán nhanh cho nhiều tài khoản</span></h3>
    <div class="hint">Dán danh sách proxy, mỗi dòng 1 proxy. Nhận các dạng:
      <code>host:port:user:pass</code>, <code>user:pass@host:port</code>, <code>host:port</code>,
      hoặc link đầy đủ <code>http://user:pass@host:port</code> / <code>socks5://user:pass@host:port</code>.
      <b>Chỉ dán 1 proxy</b> → tất cả tài khoản đã chọn dùng chung proxy đó. Nhiều proxy → chia lần lượt (xoay vòng): dòng 1 → tài khoản 1, dòng 2 → tài khoản 2…</div>
    <div style="display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:14px;margin-top:10px" class="bp-grid">
      <div>
        <textarea id="bpList" rows="8" spellcheck="false" style="width:100%;font-family:ui-monospace,Consolas,monospace;font-size:12.5px"
          placeholder="198.51.100.7:8000:user1:pass1&#10;203.0.113.2:8000:user2:pass2&#10;socks5://user3:pass3@1.2.3.4:1080"></textarea>
        <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:8px;font-size:12.5px">
          <label>Loại proxy (khi dòng không ghi rõ):
            <select id="bpScheme"><option value="http">HTTP</option><option value="socks5">SOCKS5</option><option value="socks5h">SOCKS5h</option></select></label>
          <label title="Tick: có nhiều proxy thì mỗi proxy chỉ gán 1 tài khoản, tài khoản thừa giữ nguyên"><input type="checkbox" id="bpNoShare"> Mỗi proxy chỉ cho 1 tài khoản</label>
        </div>
      </div>
      <div>
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;margin-bottom:6px">
          <b>Áp cho tài khoản</b>
          <span style="display:flex;gap:6px">
            <button class="ghost mini" id="bpSelAll">Tất cả</button>
            <button class="ghost mini" id="bpSelNoProxy">Chưa có proxy</button>
            <button class="ghost mini" id="bpSelNone">Bỏ chọn</button>
          </span>
        </div>
        <div id="bpAccs" style="max-height:190px;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:12.5px"></div>
      </div>
    </div>
    <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px">
      <button class="ghost" id="bpPreview">👁 Xem trước</button>
      <button id="bpApply">💾 Áp dụng proxy</button>
      <button class="secondary" id="bpTest">🔍 Kiểm tra proxy các tài khoản đã chọn</button>
      <button class="danger" id="bpRemove">✕ Gỡ proxy các tài khoản đã chọn</button>
    </div>
    <div class="tblwrap" id="bpWrap" style="margin-top:12px;overflow:auto"><table>
      <thead><tr><th>Tài khoản</th><th>Proxy hiện tại</th><th>Proxy mới</th><th>Kết quả</th><th>IP ra</th></tr></thead>
      <tbody id="bpBody"><tr><td colspan="5" class="empty">Nhập API Key để tải danh sách tài khoản</td></tr></tbody>
    </table></div>
    <style>@media (max-width:900px){#bulkProxyCard .bp-grid{grid-template-columns:1fr !important}}
      #bpWrap thead th{position:sticky;top:0;z-index:1}
      #bulkProxyCard .ok{color:var(--ok)} #bulkProxyCard .bad{color:var(--bad)} #bulkProxyCard .warn{color:var(--warn)}</style>`;

  const $b = (id) => document.getElementById(id);
  let accounts = [];
  const selected = new Set();
  const results = {}; // id -> {cls, text, ip, plan}

  function parseLine(line, scheme) {
    let s = line.trim();
    if (!s || s.startsWith('#')) return null;
    if (/^[a-z0-9+]+:\/\//i.test(s)) return s;
    const enc = encodeURIComponent;
    // host:port:user:pass (mật khẩu có thể chứa ":" hoặc "@")
    const m = s.match(/^([^:@\s]+):(\d{1,5}):([^:]+):(.+)$/);
    if (m) return `${scheme}://${enc(m[3])}:${enc(m[4])}@${m[1]}:${m[2]}`;
    if (/^[^:@\s]+:\d{1,5}$/.test(s)) return `${scheme}://${s}`;
    if (s.includes('@')) return `${scheme}://${s}`;
    throw new Error(`Không hiểu dòng proxy: "${s}"`);
  }
  function mask(url) {
    try { const u = new URL(url); return `${u.protocol}//${u.username ? decodeURIComponent(u.username) + ':***@' : ''}${u.host}`; }
    catch (_) { return url; }
  }
  function currentProxyText(a) {
    const p = a.proxy;
    if (!p) return '<span class="muted" style="color:var(--muted)">— mạng mặc định</span>';
    return esc(p.server.replace(/^(\w+:\/\/)/, `$1${p.username ? p.username + ':***@' : ''}`));
  }

  function plan() {
    const scheme = $b('bpScheme').value;
    const proxies = [];
    for (const line of $b('bpList').value.split(/\r?\n/)) { const u = parseLine(line, scheme); if (u) proxies.push(u); }
    const targets = accounts.filter((a) => selected.has(a.id));
    const out = {};
    if (!proxies.length) return { proxies, targets, out };
    const noShare = $b('bpNoShare').checked && proxies.length > 1;
    targets.forEach((a, i) => {
      if (noShare && i >= proxies.length) return;
      out[a.id] = proxies[i % proxies.length];
    });
    return { proxies, targets, out };
  }

  // Bảng chỉ cao bằng VISIBLE_ROWS dòng, nhiều hơn thì cuộn. Đo theo dòng thật vì
  // chiều cao đổi theo cỡ chữ và dòng kết quả dài; bảng đang ẩn thì đo lại khi hiện ra.
  const VISIBLE_ROWS = 10;
  function fitRows() {
    const wrap = $b('bpWrap'), table = wrap.querySelector('table'), rows = $b('bpBody').rows;
    let max = '';
    if (rows.length > VISIBLE_ROWS && wrap.offsetParent) {
      const h = rows[VISIBLE_ROWS - 1].getBoundingClientRect().bottom - table.getBoundingClientRect().top;
      max = Math.ceil(h + wrap.offsetHeight - wrap.clientHeight) + 'px';
    }
    if (wrap.style.maxHeight !== max) wrap.style.maxHeight = max;
  }
  new ResizeObserver(fitRows).observe($b('bpWrap').querySelector('table'));

  function render(planned) {
    const body = $b('bpBody');
    if (!accounts.length) { body.innerHTML = '<tr><td colspan="5" class="empty">Chưa có tài khoản</td></tr>'; return; }
    const p = planned || {};
    const ipCount = {};
    Object.values(results).forEach((r) => { if (r.ip) ipCount[r.ip] = (ipCount[r.ip] || 0) + 1; });
    body.innerHTML = accounts.map((a) => {
      const r = results[a.id] || {};
      const np = p[a.id] ? esc(mask(p[a.id])) : (selected.has(a.id) && p && Object.keys(p).length ? '<span class="warn">không đủ proxy</span>' : '');
      const dup = r.ip && ipCount[r.ip] > 1 ? ' <span class="warn" title="Nhiều tài khoản dùng chung IP ra">⚠ trùng IP</span>' : '';
      return `<tr><td>${esc(a.label || a.id)}</td><td>${currentProxyText(a)}</td><td>${np}</td>
        <td class="${r.cls || ''}">${esc(r.text || '')}</td><td>${esc(r.ip || '')}${dup}</td></tr>`;
    }).join('');
  }

  function renderAccs() {
    const box = $b('bpAccs');
    if (!accounts.length) { box.innerHTML = '<span style="color:var(--muted)">Chưa có tài khoản</span>'; return; }
    box.innerHTML = accounts.map((a) => `<label style="display:flex;gap:8px;align-items:center;padding:2px 0">
      <input type="checkbox" data-id="${esc(a.id)}" ${selected.has(a.id) ? 'checked' : ''}>
      <span>${esc(a.label || a.id)}</span>
      <span style="color:var(--muted);margin-left:auto">${a.proxy ? 'có proxy' : 'chưa có'}</span></label>`).join('');
    box.querySelectorAll('input[type=checkbox]').forEach((cb) => cb.onchange = () => {
      cb.checked ? selected.add(cb.dataset.id) : selected.delete(cb.dataset.id); safePreview();
    });
  }

  async function reload(keepSel) {
    try {
      const d = await api('/admin/accounts');
      accounts = d.accounts || [];
      if (!keepSel) { selected.clear(); accounts.forEach((a) => selected.add(a.id)); }
      renderAccs(); safePreview();
    } catch (e) { $b('bpBody').innerHTML = `<tr><td colspan="5" class="empty">${esc(e.message)}</td></tr>`; }
  }
  function safePreview() {
    try { render(plan().out); } catch (e) { render(); note(e.message, 'bad'); }
  }

  async function runPool(items, limit, fn) {
    let i = 0;
    const worker = async () => { while (i < items.length) { const it = items[i++]; await fn(it); } };
    await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  }

  $b('bpSelAll').onclick = () => { accounts.forEach((a) => selected.add(a.id)); renderAccs(); safePreview(); };
  $b('bpSelNone').onclick = () => { selected.clear(); renderAccs(); safePreview(); };
  $b('bpSelNoProxy').onclick = () => { selected.clear(); accounts.filter((a) => !a.proxy).forEach((a) => selected.add(a.id)); renderAccs(); safePreview(); };
  $b('bpPreview').onclick = safePreview;
  ['bpList', 'bpScheme', 'bpNoShare'].forEach((id) => $b(id).addEventListener('input', safePreview));
  $b('bpNoShare').addEventListener('change', safePreview);

  $b('bpApply').onclick = async () => {
    let p;
    try { p = plan(); } catch (e) { return note(e.message, 'bad'); }
    const ids = Object.keys(p.out);
    if (!p.proxies.length) return note('Chưa nhập proxy nào', 'warn');
    if (!ids.length) return note('Chưa chọn tài khoản nào', 'warn');
    const shared = ids.length > p.proxies.length;
    if (!confirm(`Gán proxy cho ${ids.length} tài khoản?` + (shared ? `\n\nLưu ý: ${p.proxies.length} proxy cho ${ids.length} tài khoản → nhiều tài khoản dùng chung IP (dễ bị Muse để ý hơn).` : ''))) return;
    const btn = $b('bpApply'); btn.disabled = true;
    let ok = 0;
    for (const id of ids) {
      results[id] = { cls: 'warn', text: 'Đang lưu…' }; render(p.out);
      try {
        await api(`/admin/accounts/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify({ proxy: { server: p.out[id] } }) });
        results[id] = { cls: 'ok', text: '✓ Đã lưu, chưa kiểm tra' }; ok++;
      } catch (e) { results[id] = { cls: 'bad', text: '✗ ' + tr(e.message) }; }
      render(p.out);
    }
    btn.disabled = false;
    note(`Đã gán proxy cho ${ok}/${ids.length} tài khoản. Bấm "Kiểm tra proxy" để thử.`, ok === ids.length ? 'ok' : 'warn');
    await reload(true); if (typeof loadPool === 'function') loadPool();
  };

  $b('bpTest').onclick = async () => {
    const targets = accounts.filter((a) => selected.has(a.id) && a.proxy);
    if (!targets.length) return note('Các tài khoản đã chọn chưa có proxy đã lưu', 'warn');
    const btn = $b('bpTest'); btn.disabled = true;
    targets.forEach((a) => { results[a.id] = { cls: 'warn', text: 'Đang kiểm tra…' }; });
    render();
    let good = 0;
    await runPool(targets, 3, async (a) => {
      try {
        const r = await api(`/admin/accounts/${encodeURIComponent(a.id)}/proxy/test`, { method: 'POST' });
        if (r.ok) { good++; results[a.id] = { cls: 'ok', text: '✓ Proxy OK · phiên Muse OK', ip: r.exit_ip }; }
        else if (r.proxy_reachable) results[a.id] = { cls: 'warn', text: '⚠ Proxy OK nhưng phiên Muse lỗi: ' + tr(r.message), ip: r.exit_ip };
        else results[a.id] = { cls: 'bad', text: '✗ ' + tr(r.message || 'Proxy lỗi'), ip: r.exit_ip };
      } catch (e) { results[a.id] = { cls: 'bad', text: '✗ ' + tr(e.message) }; }
      render();
    });
    btn.disabled = false;
    note(`Kiểm tra xong: ${good}/${targets.length} tài khoản OK`, good === targets.length ? 'ok' : 'warn');
    if (typeof loadPool === 'function') loadPool();
  };

  $b('bpRemove').onclick = async () => {
    const targets = accounts.filter((a) => selected.has(a.id) && a.proxy);
    if (!targets.length) return note('Các tài khoản đã chọn không có proxy', 'warn');
    if (!confirm(`Gỡ proxy của ${targets.length} tài khoản (trở về mạng mặc định)?`)) return;
    for (const a of targets) {
      try { await api(`/admin/accounts/${encodeURIComponent(a.id)}`, { method: 'PATCH', body: JSON.stringify({ proxy: null }) });
        results[a.id] = { cls: 'ok', text: '✓ Đã gỡ proxy' };
      } catch (e) { results[a.id] = { cls: 'bad', text: '✗ ' + tr(e.message) }; }
    }
    await reload(true); if (typeof loadPool === 'function') loadPool();
  };

  reload(false);
})();
