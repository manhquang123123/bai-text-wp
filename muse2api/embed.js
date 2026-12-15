/* Khi trang được mở bên trong tool đăng bài (tab Muse2api): ẩn tiêu đề và
   các link chuyển trang (tool đã có tab con), dùng cùng bảng màu và chế độ
   sáng/tối với tool. Mở trang trực tiếp thì file này không làm gì. */
(function () {
  if (window.self === window.top) return;
  var root = document.documentElement;
  root.classList.add("m2a-embed");
  var q = new URLSearchParams(location.search);
  function setTheme(t) { root.setAttribute("data-tool-theme", t === "light" ? "light" : "dark"); }
  setTheme(q.get("theme"));
  window.addEventListener("message", function (e) {
    if (e.source === window.parent && e.data && e.data.toolTheme) setTheme(e.data.toolTheme);
  });

  var dark = "--bg:#18191a;--bg2:#1f2021;--panel:#242526;--panel2:#242526;--line:#3a3b3c;--line2:#4e4f50;" +
    "--text:#e4e6eb;--muted:#b0b3b8;--accent:#1877f2;--accent2:#166fe5;--accent-2:#1c3a5c;--input:#3a3b3c;" +
    "--ok:#42b72a;--err:#ff7a7a;--bad:#ff7a7a;--warn:#e8b339;color-scheme:dark";
  var light = "--bg:#f0f2f5;--bg2:#fff;--panel:#fff;--panel2:#fff;--line:#dddfe2;--line2:#ccd0d5;" +
    "--text:#1c1e21;--muted:#606770;--accent:#1877f2;--accent2:#166fe5;--accent-2:#e7f3ff;--input:#fff;" +
    "--ok:#2d8a1e;--err:#c00;--bad:#c00;--warn:#8a5a00;color-scheme:light";
  var css =
    "html.m2a-embed[data-tool-theme=dark]{" + dark + "}" +
    "html.m2a-embed[data-tool-theme=light]{" + light + "}" +
    "html.m2a-embed body{background:var(--bg);color:var(--text);font-family:system-ui,'Segoe UI',Arial,sans-serif}" +
    "html.m2a-embed header{background:var(--panel);backdrop-filter:none}" +
    "html.m2a-embed header>h1,html.m2a-embed header>a,html.m2a-embed .logo{display:none}" +
    "html.m2a-embed header:has(>#topInfo:empty){display:none}" +
    "html.m2a-embed .card{background:var(--panel);border-color:var(--line)}" +
    "html.m2a-embed button.primary{color:#fff}" +
    /* trang quản trị vốn chỉ có nền tối: sửa các màu viết cứng khi tool để sáng */
    "html.m2a-embed[data-tool-theme=light] nav.tabs button:hover{background:rgba(0,0,0,.04)}" +
    "html.m2a-embed[data-tool-theme=light] .banner code{background:rgba(0,0,0,.07);color:#1c3a5c}";
  var style = document.createElement("style");
  style.textContent = css;
  (document.head || root).appendChild(style);
})();
