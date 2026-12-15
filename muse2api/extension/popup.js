/* Muse2API Cookie 导入 —— 读取 muse.ai 的 cookie 并 POST 到 muse2api 服务。
 *
 * 关键点：用 chrome.cookies 而不是 document.cookie。
 * muse.ai 的关键会话 cookie（hatch_sess / hatch_vml）带 httpOnly，
 * 网页 JS 读不到，只有浏览器扩展的 cookies 接口能拿到。
 * hatch_gw 是可重新签发的路由缓存，不应阻止账号导入。
 */

const $ = (id) => document.getElementById(id);
const STORE = 'muse2api_ext_cfg';
// muse2api chạy trên chính máy này (config.js có thể đổi địa chỉ nếu đổi cổng)
const BASE = String((window.M2A_DEFAULTS || {}).base || 'http://127.0.0.1:18620').replace(/\/+$/, '');

const ESSENTIAL = ['hatch_sess'];

/* ================= 界面语言 / UI language =================
 * 中文是源语言；英文通过下面的词典替换。
 * 新增中文文案时，请在 I18N_EN（整句，可含 {name} 占位符）或 I18N_EN_PATTERNS（服务端返回的含变量文案）里补上英文。 */
const LANG_STORE = 'muse2api_lang';
const LANG = (() => {
  try { const v = localStorage.getItem(LANG_STORE); if (v === 'en' || v === 'vi') return v; } catch (e) {}
  return 'vi';
})();
function setLang(v) {
  try { localStorage.setItem(LANG_STORE, v); } catch (e) {}
  location.reload();
}

/* 整句：中文 → 英文 */
const I18N_EN = {
  // popup.html 静态文案
  'Muse2API Cookie 导入': 'Muse2API Cookie Import',
  '把当前浏览器里 muse.ai 的登录态，一键同步到你的 muse2api 服务。':
    'Sync the muse.ai login session from this browser to your muse2api service in one click.',
  '服务地址（BASE URL）': 'Service URL (BASE URL)',
  '账号标签（可留空）': 'Account label (optional)',
  '例如 muse-main': 'e.g. muse-main',
  '读取并导入': 'Read and import',
  // popup.js 日志 / 状态
  '请先填服务地址': 'Please enter the service URL first',
  '请先填 API Key': 'Please enter the API Key first',
  '正在读取 muse.ai 的 Cookie…': 'Reading muse.ai cookies…',
  '无法确认当前窗口的 Cookie 存储区。请在已登录 Muse 的窗口中打开扩展，并确认已允许扩展在无痕/InPrivate 模式运行。':
    'Cannot identify the current window\'s cookie store. Open the extension in the window signed in to Muse, and allow it in Incognito/InPrivate mode if needed.',
  '正在读取当前{window}窗口的 muse.ai Cookie…': 'Reading muse.ai cookies from the current {window} window…',
  '无痕/InPrivate': 'Incognito/InPrivate',
  '普通': 'regular',
  '\nCookie 来源：当前{window}窗口。导入仅保存登录态，请到管理页测试账号。':
    '\nCookie source: current {window} window. Import only saves the session; test the account on the admin page.',
  '没读到 muse.ai 的 Cookie。\n请先在这个浏览器里打开并登录 https://muse.ai/ ，再回来点一次。':
    'No muse.ai cookies found.\nOpen and log in to https://muse.ai/ in this browser first, then click again.',
  '读到 {n} 条 Cookie，但缺核心项：{missing}\n未读到登录会话，请检查当前浏览器的登录状态和扩展权限。':
    'Read {n} cookies, but missing core items such as: {missing}\nThe login session could not be read. Check this browser\'s login and extension permissions.',
  '读到 {n} 条 Cookie，正在上传到 {base} …': 'Read {n} cookies, uploading to {base} …',
  'API Key 不对（服务返回 401）。\n请到管理页「账号池」页顶部复制正确的 API Key。':
    'Invalid API Key (the service returned 401).\nCopy the correct API Key from the top of the "Account Pool" tab on the admin page.',
  '导入失败：HTTP {status}\n{body}': 'Import failed: HTTP {status}\n{body}',
  '(自动)': '(auto)',
  '未知': 'unknown',
  '✓ 导入成功\n账号标签：{label}\n账号 ID：{id}\nCookie 条数：{count}\n有效期到：{expires}\n':
    '✓ Imported successfully\nAccount label: {label}\nAccount ID: {id}\nCookie count: {count}\nValid until: {expires}\n',
  '\n注意：{warning}': '\nNote: {warning}',
  '出错了：{msg}\n\n常见原因：\n· 服务地址填错或服务没启动\n· 这个地址不是 https（或证书不被信任）\n· 浏览器拦截了跨域请求':
    'Something went wrong: {msg}\n\nCommon causes:\n· The service URL is wrong or the service is not running\n· The URL is not https (or the certificate is not trusted)\n· The browser blocked the cross-origin request',
  // 服务端（/admin/accounts）可能返回的整句
  '未解析到任何 cookie，请检查格式': 'No cookies could be parsed; please check the format',
  '缺少 Authorization: Bearer <key>': 'Missing Authorization: Bearer <key>',
  'API key 无效': 'Invalid API key',
};

/* 含富文本的块：data-i18n="key" → 英文 innerHTML */
const I18N_EN_HTML = {
  steps: '<b>Before you start, check two things:</b><br>\n'
    + '    1. You are logged in to <a href="https://muse.ai/" target="_blank"\n'
    + '       style="color:#4f8cff">muse.ai</a> in <b>this browser</b> (you can see the chat interface).<br>\n'
    + '    2. The service URL and API Key above are filled in (you can copy them from the top of the "Account Pool" tab on the muse2api admin page).',
  foot: 'This extension does only one thing: it uses the browser\'s <code>chrome.cookies</code> API to read muse.ai\n'
    + '    cookies (including the httpOnly ones) and POSTs them to the service URL you entered.\n'
    + '    Nothing is collected or uploaded to any third-party server.',
};

/* 服务端返回的含变量文案：[正则, 替换串] */
const I18N_EN_PATTERNS = [
  [/^缺少核心 cookie：(.*)，该账号可能无法生成$/s, 'Missing core cookies: $1; this account may not be able to generate'],
];

/* Tiếng Việt: Trung → Việt (cùng khoá với I18N_EN) */
const I18N_VI = {
  'Muse2API Cookie 导入': 'Muse2API · Nhập cookie',
  '把当前浏览器里 muse.ai 的登录态，一键同步到你的 muse2api 服务。':
    'Đồng bộ phiên đăng nhập muse.ai trong trình duyệt này sang muse2api chỉ với một lần bấm.',
  '服务地址（BASE URL）': 'Địa chỉ dịch vụ (BASE URL)',
  '账号标签（可留空）': 'Tên tài khoản (có thể để trống)',
  '例如 muse-main': 'vd: muse-01',
  '读取并导入': 'Đọc và nhập',
  '请先填服务地址': 'Hãy điền địa chỉ dịch vụ trước',
  '请先填 API Key': 'Hãy điền API Key trước',
  '正在读取 muse.ai 的 Cookie…': 'Đang đọc cookie muse.ai…',
  '无法确认当前窗口的 Cookie 存储区。请在已登录 Muse 的窗口中打开扩展，并确认已允许扩展在无痕/InPrivate 模式运行。':
    'Không xác định được kho cookie của cửa sổ hiện tại. Hãy mở tiện ích trong cửa sổ đã đăng nhập Muse, và cho phép tiện ích chạy ở chế độ ẩn danh/InPrivate nếu cần.',
  '正在读取当前{window}窗口的 muse.ai Cookie…': 'Đang đọc cookie muse.ai từ cửa sổ {window} hiện tại…',
  '无痕/InPrivate': 'ẩn danh/InPrivate',
  '普通': 'thường',
  '\nCookie 来源：当前{window}窗口。导入仅保存登录态，请到管理页测试账号。':
    '\nNguồn cookie: cửa sổ {window} hiện tại. Nhập chỉ lưu phiên đăng nhập; hãy vào trang quản trị bấm "Kiểm tra" tài khoản.',
  '没读到 muse.ai 的 Cookie。\n请先在这个浏览器里打开并登录 https://muse.ai/ ，再回来点一次。':
    'Không đọc được cookie muse.ai.\nHãy mở và đăng nhập https://muse.ai/ trong trình duyệt này trước, rồi bấm lại.',
  '读到 {n} 条 Cookie，但缺核心项：{missing}\n未读到登录会话，请检查当前浏览器的登录状态和扩展权限。':
    'Đọc được {n} cookie nhưng thiếu mục chính: {missing}\nChưa đọc được phiên đăng nhập; kiểm tra trạng thái đăng nhập và quyền của tiện ích.',
  '读到 {n} 条 Cookie，正在上传到 {base} …': 'Đọc được {n} cookie, đang gửi lên {base} …',
  'API Key 不对（服务返回 401）。\n请到管理页「账号池」页顶部复制正确的 API Key。':
    'API Key sai (dịch vụ trả 401).\nHãy sao chép đúng API Key ở đầu tab "Kho tài khoản" trên trang quản trị.',
  '导入失败：HTTP {status}\n{body}': 'Nhập thất bại: HTTP {status}\n{body}',
  '(自动)': '(tự động)',
  '未知': 'không rõ',
  '✓ 导入成功\n账号标签：{label}\n账号 ID：{id}\nCookie 条数：{count}\n有效期到：{expires}\n':
    '✓ Nhập thành công\nTên tài khoản: {label}\nID tài khoản: {id}\nSố cookie: {count}\nHiệu lực đến: {expires}\n',
  '\n注意：{warning}': '\nLưu ý: {warning}',
  '出错了：{msg}\n\n常见原因：\n· 服务地址填错或服务没启动\n· 这个地址不是 https（或证书不被信任）\n· 浏览器拦截了跨域请求':
    'Có lỗi: {msg}\n\nNguyên nhân thường gặp:\n· Địa chỉ dịch vụ sai hoặc dịch vụ chưa chạy (mở tool bằng Chay_WebAppWindows.bat)\n· Địa chỉ phải ghi rõ http:// khi chạy trên máy, vd http://127.0.0.1:18620\n· Trình duyệt chặn request khác nguồn',
  '未解析到任何 cookie，请检查格式': 'Không đọc được cookie nào; kiểm tra lại định dạng',
  '缺少 Authorization: Bearer <key>': 'Thiếu Authorization: Bearer <key>',
  'API key 无效': 'API key không hợp lệ',
};
const I18N_VI_HTML = {
  steps: '<b>Trước khi bắt đầu, kiểm tra hai điều:</b><br>\n'
    + '    1. Bạn đã đăng nhập <a href="https://muse.ai/" target="_blank" style="color:#4f8cff">muse.ai</a> trên <b>chính trình duyệt này</b> (thấy được giao diện chat).<br>\n'
    + '    2. Tool đang mở (muse2api chạy cùng tool).<br>\n'
    + '    Thêm tài khoản khác: đăng xuất muse.ai, đăng nhập tài khoản tiếp theo, rồi bấm "Đọc và nhập" lần nữa.',
  foot: 'Tiện ích này chỉ làm một việc: dùng API <code>chrome.cookies</code> của trình duyệt để đọc cookie muse.ai\n'
    + '    (kể cả httpOnly) và gửi (POST) tới muse2api trên chính máy này.\n'
    + '    Không thu thập hay gửi dữ liệu tới máy chủ bên thứ ba nào.',
};
const I18N_VI_PATTERNS = [
  [/^缺少核心 cookie：(.*)，该账号可能无法生成$/s, 'Thiếu cookie chính: $1; tài khoản này có thể không tạo được'],
];

const I18N_D = LANG === 'vi' ? I18N_VI : I18N_EN;
const I18N_D_HTML = LANG === 'vi' ? I18N_VI_HTML : I18N_EN_HTML;
const I18N_D_PATTERNS = LANG === 'vi' ? I18N_VI_PATTERNS : I18N_EN_PATTERNS;

function t(s, vars) {
  let out = s;
  if (LANG !== 'zh' && typeof s === 'string') {
    if (Object.prototype.hasOwnProperty.call(I18N_D, s)) out = I18N_D[s];
    else for (const [re, rep] of I18N_D_PATTERNS) if (re.test(s)) { out = s.replace(re, rep); break; }
  }
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
  return out;
}

function applyLang() {
  $('langSel').value = LANG;
  if (LANG === 'zh') return;
  document.documentElement.lang = LANG;
  document.title = t(document.title);
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const html = I18N_D_HTML[el.dataset.i18n];
    if (html) el.innerHTML = html;
  });
  document.querySelectorAll('[data-i18n-text]').forEach((el) => {
    el.textContent = t(el.textContent.trim());
  });
  document.querySelectorAll('[placeholder]').forEach((el) => {
    el.placeholder = t(el.placeholder);
  });
}

function log(html, cls) {
  const el = $('log');
  el.className = 'show';
  el.innerHTML = cls ? `<span class="${cls}">${html}</span>` : html;
}

async function loadCfg() {
  const o = await chrome.storage.local.get(STORE);
  const c = o[STORE] || {};
  if (c.label) $('label').value = c.label;
}

async function saveCfg() {
  // chỉ nhớ tên; ghi đè luôn địa chỉ và key mà bản cũ từng lưu
  await chrome.storage.local.set({ [STORE]: { label: $('label').value.trim() } });
}

async function grabCookies() {
  // A spanning extension shares its regular context with incognito windows.
  // Select the active tab's store explicitly; never guess or fall back.
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const stores = await chrome.cookies.getAllCookieStores();
  const store = tab && stores.find((s) => s.tabIds.includes(tab.id));
  if (!store) {
    throw new Error(t('无法确认当前窗口的 Cookie 存储区。请在已登录 Muse 的窗口中打开扩展，并确认已允许扩展在无痕/InPrivate 模式运行。'));
  }
  const windowKind = t(tab.incognito ? '无痕/InPrivate' : '普通');
  log(t('正在读取当前{window}窗口的 muse.ai Cookie…', { window: windowKind }));
  // URL filtering excludes unrelated subdomains and paths. Chrome orders
  // matches by longest path, then earliest creation time (as cookies.get does).
  const all = await chrome.cookies.getAll({ url: 'https://muse.ai/api/session', storeId: store.id });
  const out = Object.create(null), exp = Object.create(null);
  for (const c of all) {
    if (Object.prototype.hasOwnProperty.call(out, c.name)) continue;
    out[c.name] = c.value;
    if (c.expirationDate) exp[c.name] = Math.floor(c.expirationDate);
  }
  return { cookies: out, expires: exp, windowKind };
}

async function run() {
  const base = BASE;
  const label = $('label').value.trim();

  $('go').disabled = true;
  log(t('正在读取 muse.ai 的 Cookie…'));

  try {
    const { cookies, expires, windowKind } = await grabCookies();
    const names = Object.keys(cookies);
    if (!names.length) {
      return log(t('没读到 muse.ai 的 Cookie。\n请先在这个浏览器里打开并登录 '
                 + 'https://muse.ai/ ，再回来点一次。'), 'bad');
    }
    const missing = ESSENTIAL.filter((n) => !cookies[n]);
    if (missing.length) {
      log(t('读到 {n} 条 Cookie，但缺核心项：{missing}\n'
          + '未读到登录会话，请检查当前浏览器的登录状态和扩展权限。',
          { n: names.length, missing: missing.join(LANG === 'en' ? ', ' : '、') }), 'warn');
      return;
    }

    log(t('读到 {n} 条 Cookie，正在上传到 {base} …', { n: names.length, base }));

    const r = await fetch(base + '/admin/accounts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ label, cookies, expires }),
    });

    const text = await r.text();
    let data;
    try { data = JSON.parse(text); } catch (e) { data = { raw: text }; }

    if (r.status === 401) {
      return log('Dịch vụ vẫn đòi API Key: hãy đóng tool, mở lại để chạy bản mới rồi thử lại.', 'bad');
    }
    if (!r.ok) {
      const body = typeof data.detail === 'string' ? t(data.detail) : text.slice(0, 300);
      return log(t('导入失败：HTTP {status}\n{body}', { status: r.status, body }), 'bad');
    }

    const a = (data.added && data.added[0]) || {};
    await saveCfg();
    log(t('✓ 导入成功\n账号标签：{label}\n账号 ID：{id}\nCookie 条数：{count}\n有效期到：{expires}\n', {
          label: a.label || label || t('(自动)'),
          id: a.id || '?',
          count: a.cookie_count || names.length,
          expires: a.expires_at ? new Date(a.expires_at * 1000).toLocaleString() : t('未知'),
        })
        + t('\nCookie 来源：当前{window}窗口。导入仅保存登录态，请到管理页测试账号。', { window: windowKind })
        + (data.warning ? t('\n注意：{warning}', { warning: t(data.warning) }) : ''), 'ok');
  } catch (e) {
    log('Có lỗi: ' + (e && e.message ? e.message : String(e))
        + '\n\nThường do tool chưa mở. Mở tool rồi bấm lại.', 'bad');
  } finally {
    $('go').disabled = false;
  }
}

applyLang();
$('langSel').addEventListener('change', (e) => setLang(e.target.value));
$('go').addEventListener('click', run);
loadCfg();
