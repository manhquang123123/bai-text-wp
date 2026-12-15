/* Bản dịch tiếng Việt cho trang quản trị muse2api.
 * Khoá là câu tiếng Trung gốc trong admin.html; giá trị là tiếng Việt.
 * Câu mới trong bản gốc chưa có ở đây sẽ hiển thị tiếng Trung — bổ sung vào I18N_VI. */
const I18N_VI = {
 "排队与生成时限": "Giới hạn thời gian xếp hàng và tạo",
 "排队不占用生成时限。任务获得并发槽位和账号后开始计算生成时间；重试时等待账号也不计入。": "Thời gian xếp hàng không tính vào thời gian tạo. Thời gian tạo chỉ bắt đầu khi đã có luồng và tài khoản; thời gian chờ tài khoản khi thử lại cũng không tính.",
 "独立排队时限（秒，0 为不限）": "Giới hạn xếp hàng riêng (giây; 0 = không giới hạn)",
 "保存排队设置": "Lưu cài đặt xếp hàng",
 "排队设置已保存": "Đã lưu cài đặt xếp hàng",
 "播放视频": "Phát video",
 "关闭预览": "Đóng xem trước",
 "代理配置已保存，账号浏览器状态待测试": "Đã lưu proxy; cần kiểm tra lại trình duyệt của tài khoản",
 "代理地址或完整链接": "Địa chỉ proxy hoặc link đầy đủ",
 "可直接粘贴包含用户名和密码的 HTTP、SOCKS5 或 SOCKS5h 链接，立即测试，无需先保存。": "Dán link HTTP, SOCKS5 hoặc SOCKS5h (kèm tài khoản/mật khẩu nếu có) và kiểm tra ngay, không cần lưu trước.",
 "手动填写认证信息（可选）": "Nhập thông tin xác thực thủ công (tuỳ chọn)",
 "测试连通性": "Kiểm tra kết nối",
 "请输入代理链接": "Nhập link proxy",
 "请输入代理链接或先保存该账号的代理": "Nhập link proxy hoặc lưu proxy cho tài khoản này trước",
 "正在通过当前输入的代理检测出口与 Muse 会话…": "Đang kiểm tra IP ra và phiên Muse qua proxy vừa nhập…",
 "取消": "Huỷ",
 "http://proxy.example.com:8080 或 socks5://proxy.example.com:1080": "http://proxy.example.com:8080 hoặc socks5://proxy.example.com:1080",
 "请先保存该账号的代理": "Hãy lưu proxy cho tài khoản này trước",
 "账号正在执行任务或检测，请稍后再试": "Tài khoản đang chạy task hoặc đang kiểm tra; thử lại sau",
 "账号正在执行任务或检测，请稍后再修改代理": "Tài khoản đang chạy task hoặc đang kiểm tra; chờ xong rồi mới đổi proxy",
 "代理已修改，请重新测试": "Đã đổi proxy; hãy kiểm tra lại tài khoản",
 "请先保存该账号的 HTTP 代理": "Hãy lưu proxy HTTP cho tài khoản này trước",
 "代理出口检测未成功，请检查代理连接或认证": "Kiểm tra IP ra qua proxy không thành công; kiểm tra kết nối hoặc tài khoản proxy",
 "代理出口与 Muse 会话检查通过；生成能力请使用账号测试和实际任务验证": "Proxy và phiên Muse đều OK; hãy kiểm tra trình duyệt tài khoản và chạy thử một task để chắc chắn tạo được",
 "代理可连接，但 Muse 会话认证失败，请重新导入 Cookie": "Proxy kết nối được nhưng phiên Muse xác thực thất bại; hãy nhập lại cookie",
 "代理出口检测失败，请检查代理地址、认证和网络": "Kiểm tra IP ra qua proxy thất bại; kiểm tra máy chủ, tài khoản proxy và mạng",
 "账号代理认证失败 (HTTP 407)，请检查代理用户名和密码": "Xác thực proxy thất bại (HTTP 407); kiểm tra tên đăng nhập và mật khẩu proxy",
 "账号代理认证失败 (HTTP 407)，未完成 VM 唤醒": "Xác thực proxy thất bại (HTTP 407); chưa đánh thức được VM",
 "账号代理认证失败 (HTTP 407)，未完成 VM 状态确认": "Xác thực proxy thất bại (HTTP 407); chưa xác nhận được trạng thái VM",
 "账号代理浏览器连接失败，请检查节点或认证；未回退直连": "Trình duyệt không kết nối được qua proxy của tài khoản; kiểm tra node hoặc tài khoản proxy. Không tự chuyển sang kết nối trực tiếp",
 "代理未测试": "Proxy chưa kiểm tra",
 "代理已连通": "Proxy kết nối được",
 "代理未通过": "Proxy lỗi",
 "代理未确认": "Proxy chưa xác nhận",
 "账号代理": "Proxy của tài khoản",
 "该账号的浏览器、会话检测与保活使用同一代理。代理失败会报告错误，不会自动直连。": "Trình duyệt, kiểm tra phiên và giữ phiên của tài khoản đều dùng chung proxy này. Proxy lỗi sẽ báo lỗi, không tự chuyển sang kết nối trực tiếp.",
 "连接方式": "Chế độ kết nối",
 "默认网络": "Mạng mặc định",
 "指定代理": "Dùng proxy",
 "代理": "Proxy",
 "代理地址": "Máy chủ proxy",
 "代理用户名（可选）": "Tên đăng nhập proxy (tuỳ chọn)",
 "代理密码": "Mật khẩu proxy",
 "支持 HTTP 与 SOCKS5（socks5/socks5h）代理及用户名/密码认证。127.0.0.1 指部署服务器，不是你的电脑。": "Hỗ trợ proxy HTTP và SOCKS5 (socks5/socks5h), có thể kèm tên đăng nhập/mật khẩu. 127.0.0.1 là máy chạy server, không phải máy tính của bạn.",
 "密码不会回显。地址与用户名不变时，留空保留已保存密码；修改地址或用户名后请重新输入密码。": "Mật khẩu đã lưu không bao giờ hiển thị. Để trống thì giữ nguyên nếu máy chủ và tên đăng nhập không đổi; đổi một trong hai thì phải nhập lại.",
 "账号正在执行任务时，请稍后再修改代理。保存后，下次请求使用新设置。": "Chờ task đang chạy của tài khoản xong rồi mới sửa proxy. Thay đổi đã lưu áp dụng từ request tiếp theo.",
 "测试已保存代理": "Kiểm tra proxy đã lưu",
 "移除代理": "Xoá proxy",
 "代理已保存，下次请求生效": "Đã lưu proxy; áp dụng từ request tiếp theo",
 "代理已移除，恢复默认网络": "Đã xoá proxy; trở lại mạng mặc định",
 "请先保存代理设置，再重新打开此窗口测试": "Hãy lưu cài đặt proxy trước, rồi mở lại hộp thoại này để kiểm tra",
 "代理连通：已确认": "Kết nối proxy: đã xác nhận",
 "代理连通：未通过": "Kết nối proxy: thất bại",
 "代理连通：未确认": "Kết nối proxy: chưa xác nhận",
 "Muse 会话：已确认": "Phiên Muse: đã xác nhận",
 "Muse 会话：未通过": "Phiên Muse: thất bại",
 "Muse 会话：未确认": "Phiên Muse: chưa xác nhận",
 "账号或任务正在使用中，请稍后重试 (HTTP 409)": "Tài khoản hoặc task đang bận; thử lại sau (HTTP 409)",
 "muse2api · 账号池控制台": "muse2api · Quản lý kho tài khoản",
 "Muse 网页额度 · 反代 API": "Lượt miễn phí Muse web · API trung gian",
 "打开 GitHub 开源仓库 (https://github.com/czg86389-hub/muse2api)": "Mở kho mã nguồn GitHub (https://github.com/czg86389-hub/muse2api)",
 "GitHub 仓库": "Kho GitHub",
 "查看官方仓库最新版本状态与更新通知": "Xem phiên bản mới nhất và thông báo cập nhật từ kho chính thức",
 "版本检测": "Kiểm tra phiên bản",
 "服务": "Dịch vụ",
 "账号": "Tài khoản",
 "浏览器": "Trình duyệt",
 "自动刷新": "Tự làm mới",
 "粘贴 m2a_ 开头的密钥": "Dán key bắt đầu bằng m2a_",
 "保存": "Lưu",
 "检测到 muse2api 官方仓库发布了新版本更新！": "Kho chính thức đã phát hành phiên bản muse2api mới!",
 "新版本": "Phiên bản mới",
 "官方仓库已有新功能或性能优化提交，点击右侧按钮即可一键在线升级（自动保留本地 .env 密钥与账号池数据）。": "Kho chính thức có tính năng mới hoặc cải thiện hiệu năng. Bấm nút bên phải để nâng cấp trực tuyến (giữ nguyên key trong .env và dữ liệu kho tài khoản).",
 "⚡ 一键在线升级并重启": "⚡ Nâng cấp trực tuyến và khởi động lại",
 "查看更新内容": "Xem thay đổi",
 "暂不提醒": "Nhắc tôi sau",
 "仓库版本检测与更新": "Kiểm tra phiên bản kho chính thức & nâng cấp trực tuyến",
 "检测中…": "Đang kiểm tra…",
 "⚡ 一键从 GitHub 在线更新并重启": "⚡ Cập nhật từ GitHub và khởi động lại",
 "🔍 立即重新检测更新": "🔍 Kiểm tra cập nhật ngay",
 "查看 GitHub 完整提交记录 ↗": "Xem toàn bộ lịch sử commit trên GitHub ↗",
 "账号池": "Kho tài khoản",
 "获取 Cookie": "Lấy cookie",
 "任务记录": "Tác vụ",
 "媒体库": "Thư viện media",
 "接口测试": "Thử API",
 "接入文档": "Tài liệu tích hợp",
 "去重新登录": "Đăng nhập lại",
 "接入信息": "Thông tin kết nối",
 "下游项目填这两个值": "Điền hai giá trị này vào dự án của bạn",
 "把下面两项填进你的项目就能调用。BASE URL 就是接口地址前缀。": "Điền hai giá trị dưới đây vào dự án để bắt đầu gọi API. BASE URL là tiền tố địa chỉ API.",
 "BASE URL（接口地址）": "BASE URL (địa chỉ API)",
 "复制": "Sao chép",
 "API Key（访问密钥）": "API Key (khoá truy cập)",
 "显示": "Hiện",
 "重新生成": "Tạo lại",
 "账号总数": "Tổng tài khoản",
 "可用": "Khả dụng",
 "异常": "Lỗi",
 "已禁用": "Đã tắt",
 "媒体文件": "File media",
 "添加账号": "Thêm tài khoản",
 "支持批量": "Hỗ trợ nhập hàng loạt",
 "账号标签（单条导入用）": "Tên tài khoản (nhập lẻ)",
 "例如 muse-main": "vd: muse-chinh",
 "Cookie 字符串": "Chuỗi cookie",
 "hatch_sess=...; hatch_vml=...\n或批量：\nacc-01 | hatch_sess=...; hatch_vml=...\nacc-02 | hatch_sess=...; hatch_vml=...": "hatch_sess=...; hatch_vml=...\\nhoặc nhập hàng loạt:\\nacc-01 | hatch_sess=...; hatch_vml=...\\nacc-02 | hatch_sess=...; hatch_vml=...",
 "导入账号": "Nhập tài khoản",
 "清空": "Xoá trắng",
 "账号列表": "Tài khoản",
 "● 自动保活轮转中 (30m)": "● Đang tự xoay vòng giữ phiên (30 phút)",
 "⚡ 一键保活所有账号": "⚡ Giữ phiên tất cả tài khoản ngay",
 "标签": "Tên",
 "账号 ID": "ID tài khoản",
 "状态": "Trạng thái",
 "有效期": "Hết hạn",
 "额度": "Lượt dùng",
 "启用": "Bật",
 "最后使用": "Dùng lần cuối",
 "备注": "Ghi chú",
 "操作": "Thao tác",
 "加载中…": "Đang tải…",
 "方式一：浏览器扩展": "Cách 1: Tiện ích trình duyệt",
 "推荐 · 零命令行 · 全平台": "Khuyên dùng · Không cần dòng lệnh · Mọi hệ điều hành",
 "下载并解压扩展": "Tải và giải nén tiện ích",
 "⬇ 下载 muse2api-extension.zip": "⬇ Tải muse2api-extension.zip",
 "查看包含哪些文件": "Xem các file bên trong",
 "在浏览器里加载扩展": "Nạp tiện ích vào trình duyệt",
 "以 Chrome 为例（Edge / Brave / 360 极速 等 Chromium 内核浏览器步骤类似）：": "Ví dụ với Chrome (Edge / Brave / Cốc Cốc và các trình duyệt nhân Chromium khác tương tự):",
 "登录 muse.ai，然后点扩展图标导入": "Đăng nhập muse.ai, rồi bấm biểu tượng tiện ích để nhập",
 "BASE URL（填进扩展）": "BASE URL (điền vào tiện ích)",
 "API Key（填进扩展）": "API Key (điền vào tiện ích)",
 "方式二：手动复制": "Cách 2: Sao chép thủ công",
 "零安装 · 兜底": "Không cần cài · Phương án dự phòng",
 "方式三：粘贴导入 / 本机脚本": "Cách 3: Dán để nhập / script chạy trên máy",
 "进阶": "Nâng cao",
 "已经拿到 cookie 串的话，直接粘在这里导入（方式二手动复制的串也粘这里）。": "Nếu đã có chuỗi cookie, dán vào đây để nhập (chuỗi sao chép thủ công ở Cách 2 cũng dán ở đây).",
 "账号标签": "Tên tài khoản",
 "例如 acc-01": "vd: acc-01",
 "① 下载脚本": "① Tải script",
 "查看源码": "Xem mã nguồn",
 "② 运行（地址和密钥已帮你填好）": "② Chạy script (địa chỉ và key đã điền sẵn)",
 "正在生成命令…": "Đang tạo lệnh…",
 "③ 在弹出的浏览器窗口里登录 muse.ai → 脚本自动抓取并上传 → 自动关窗。": "③ Đăng nhập muse.ai trong cửa sổ trình duyệt vừa mở → script tự lấy và tải cookie lên → cửa sổ tự đóng.",
 "Cookie 有效期说明": "Thời hạn cookie",
 "实测": "Đo thực tế",
 "实测 muse.ai 各条 cookie 的有效期（不同账号可能略有差异）：": "Thời hạn đo thực tế của từng cookie muse.ai (có thể chênh nhẹ giữa các tài khoản):",
 "实测有效期": "Thời hạn thực tế",
 "作用": "Công dụng",
 "是": "Có",
 "约 30 天": "~30 ngày",
 "主会话，决定能不能登录": "Phiên chính; quyết định có đang đăng nhập hay không",
 "约 1 年": "~1 năm",
 "网关令牌": "Token cổng",
 "约 2 天": "~2 ngày",
 "设备标识（匿名访客也有，不是登录凭证）": "ID thiết bị (khách vãng lai cũng có; không phải thông tin đăng nhập)",
 "生成任务记录": "Tác vụ tạo",
 "生视频是异步任务，状态会从 queued → processing → succeeded / failed。": "Tạo video chạy bất đồng bộ; trạng thái đi từ đang xếp hàng → đang xử lý → thành công / thất bại.",
 "刷新": "Làm mới",
 "清空全部": "Xoá hết",
 "任务 ID": "ID tác vụ",
 "类型": "Loại",
 "提示词": "Prompt",
 "耗时": "Thời lượng",
 "创建时间": "Tạo lúc",
 "结果 / 错误": "Kết quả / Lỗi",
 "所有已生成并落盘的图片 / 视频，可直接下载或把链接给下游项目使用。": "Toàn bộ ảnh / video đã tạo được lưu trên ổ đĩa. Tải trực tiếp hoặc đưa link cho dự án khác dùng.",
 "全选": "Chọn tất cả",
 "删除选中 (": "Xoá mục đã chọn (",
 "在线生图测试": "Thử tạo ảnh",
 "真实调用 muse.ai 生成，图片约 10–30 秒返回。": "Gọi muse.ai thật; ảnh trả về sau khoảng 10–30 giây.",
 "比例": "Tỉ lệ khung",
 "开始生成图片": "Tạo ảnh",
 "在线生视频测试": "Thử tạo video",
 "异步任务，一般 60–120 秒完成，页面会自动轮询进度。": "Tác vụ bất đồng bộ, thường xong trong 60–120 giây; trang tự theo dõi tiến độ.",
 "时长(秒)": "Thời lượng (giây)",
 "开始生成视频": "Tạo video",
 "接入说明": "Hướng dẫn tích hợp",
 "1. 可用模型": "1. Các model có sẵn",
 "模型 ID": "ID model",
 "用途": "Công dụng",
 "接口": "Endpoint",
 "文本 / 代码对话（支持流式）": "Chat văn bản / code (hỗ trợ streaming)",
 "文生图 / 图像编辑": "Tạo ảnh từ chữ / sửa ảnh",
 "文生视频 / 图生视频": "Tạo video từ chữ / từ ảnh",
 "2. 对话 / 写代码": "2. Chat / lập trình",
 "# 非流式": "# Không streaming",
 "'{\"model\":\"muse-spark\",\"messages\":[{\"role\":\"user\",\"content\":\"写一个 Python 快排\"}]}'": "'{\"model\":\"muse-spark\",\"messages\":[{\"role\":\"user\",\"content\":\"Viết hàm quicksort bằng Python\"}]}'",
 "# 流式：加 \"stream\":true，返回标准 SSE（data: {...} / data: [DONE]）": "# Streaming: thêm \"stream\":true để nhận SSE chuẩn (data: {...} / data: [DONE])",
 "3. 生图（curl）": "3. Tạo ảnh (curl)",
 "'{\"prompt\":\"一只戴宇航头盔的柴犬\",\"size\":\"1:1\",\"response_format\":\"url\"}'": "'{\"prompt\":\"Chú chó Shiba đội mũ phi hành gia\",\"size\":\"1:1\",\"response_format\":\"url\"}'",
 "# 返回": "# Kết quả trả về",
 "\"一只戴宇航头盔的柴犬\"": "\"Chú chó Shiba đội mũ phi hành gia\"",
 "# url 是完整绝对地址，可直接给下游渲染 / 下载；/v1/media/* 无需鉴权。": "# url là địa chỉ tuyệt đối đầy đủ, ứng dụng khác có thể hiển thị / tải trực tiếp; /v1/media/* không cần xác thực.",
 "# 想要 base64 就传 \"response_format\":\"b64_json\"。": "# Muốn base64 thì truyền \"response_format\":\"b64_json\".",
 "4. 生视频（curl，异步）": "4. Tạo video (curl, bất đồng bộ)",
 "# ① 创建任务": "# ① Tạo tác vụ",
 "'{\"prompt\":\"一只小猫在草地上走动\",\"duration\":5,\"size\":\"16:9\"}'": "'{\"prompt\":\"Chú mèo con đi trên bãi cỏ\",\"duration\":5,\"size\":\"16:9\"}'",
 "# ② 轮询结果": "# ② Hỏi kết quả định kỳ",
 "5. Python（openai SDK 兼容）": "5. Python (tương thích openai SDK)",
 "# 生图": "# Tạo ảnh",
 "# 生视频（走原生接口，因为是异步任务）": "# Tạo video (dùng endpoint gốc vì chạy bất đồng bộ)",
 "\"小猫走动\"": "\"Chú mèo con đang đi\"",
 "6. 管理接口": "6. API quản trị",
 "方法": "Phương thức",
 "路径": "Đường dẫn",
 "说明": "Mô tả",
 "服务总览 + 账号池 + 最近任务": "Tổng quan dịch vụ + kho tài khoản + tác vụ gần đây",
 "添加账号（单条 / batch 批量文本）": "Thêm tài khoản (lẻ / văn bản hàng loạt)",
 "改标签 / 启用禁用": "Đổi tên / bật hoặc tắt",
 "删除账号": "Xoá tài khoản",
 "真实校验会话有效性（顺带刷新额度）": "Kiểm tra phiên thật (đồng thời làm mới lượt dùng)",
 "实时读取该账号剩余额度": "Đọc lượt còn lại của tài khoản này trực tiếp",
 "更新该账号 cookie": "Cập nhật cookie của tài khoản này",
 "媒体库列表": "Danh sách thư viện media",
 "批量删除媒体文件": "Xoá file media hàng loạt",
 "7. 鉴权": "7. Xác thực",
 "8. 接入各类客户端 / 智能体": "8. Kết nối ứng dụng / agent",
 "凡是支持「自定义 OpenAI 兼容端点」的客户端，都只填三个值就能用：": "Mọi ứng dụng hỗ trợ \"endpoint tuỳ chỉnh tương thích OpenAI\" đều dùng được, chỉ cần ba giá trị:",
 "配置项": "Thiết lập",
 "填什么": "Giá trị",
 "Base URL / API 地址": "Base URL / Địa chỉ API",
 "http://<你的服务器IP或域名>:18610/v1": "http://<IP-hoặc-tên-miền-server>:18610/v1",
 "m2a_...（本页顶部「接入信息」里那个）": "m2a_... (key ở mục \"Thông tin kết nối\" đầu trang này)",
 "模型名": "Tên model",
 "按客户端类型看能不能用": "Mức tương thích theo loại ứng dụng",
 "客户端类型": "Loại ứng dụng",
 "依赖能力": "Yêu cầu",
 "对话 / 聊天类（桌面端、Web UI、浏览器插件）": "Ứng dụng chat (desktop, Web UI, tiện ích trình duyệt)",
 "✅ 可用": "✅ Dùng được",
 "流式输出（打字机效果）": "Xuất dạng streaming (hiệu ứng gõ chữ)",
 "stream:true（标准 SSE）": "stream:true (SSE chuẩn)",
 "代码补全 / 内联补全插件": "Plugin gợi ý code / hoàn thành code",
 "翻译 / 总结 / 解释类工具": "Công cụ dịch / tóm tắt / giải thích",
 "画图类客户端": "Ứng dụng tạo ảnh",
 "视频生成客户端": "Ứng dụng tạo video",
 "POST /v1/videos（异步轮询）": "POST /v1/videos (hỏi kết quả định kỳ)",
 "需要「工具调用」的自主 Agent 模式": "Chế độ agent tự động cần \"gọi công cụ\" (tool calling)",
 "⚠️ 不可用": "⚠️ Không hỗ trợ",
 "开源仓库：": "Mã nguồn:",
 "一只戴宇航头盔的柴犬，赛博朋克风格，霓虹灯背景": "Chú chó Shiba đội mũ phi hành gia, phong cách cyberpunk, nền đèn neon",
 "一只橙色小猫在草地上慢慢走动，阳光明媚": "Chú mèo cam chậm rãi đi trên bãi cỏ ngày nắng",
 "✓ 已登录": "✓ Đã đăng nhập",
 "API Key 必填": "Cần API Key",
 "已清除 API Key": "Đã xoá API Key",
 "API Key 已保存到本机浏览器，下次打开自动带上": "Đã lưu API Key trong trình duyệt này; lần sau tự dùng",
 "API Key 未填写或填写错误": "API Key thiếu hoặc sai",
 "请求参数有误 (HTTP 400)，请检查输入内容": "Tham số không hợp lệ (HTTP 400); kiểm tra lại dữ liệu nhập",
 "服务器拒绝了该请求 (HTTP 403)，请确认登录状态与访问权限": "Server từ chối yêu cầu (HTTP 403); kiểm tra trạng thái đăng nhập và quyền",
 "接口不存在 (HTTP 404)，可能是版本不匹配，请刷新页面或更新服务端": "Không tìm thấy endpoint (HTTP 404); có thể lệch phiên bản — tải lại trang hoặc cập nhật server",
 "服务端不支持该请求方式 (HTTP 405)，请刷新页面或更新服务端": "Server không hỗ trợ phương thức này (HTTP 405); tải lại trang hoặc cập nhật server",
 "提交内容过大 (HTTP 413)，请减少本次提交的数据量后重试": "Dữ liệu quá lớn (HTTP 413); giảm dung lượng gửi lên rồi thử lại",
 "请求过于频繁 (HTTP 429)，请稍等片刻后重试": "Quá nhiều yêu cầu (HTTP 429); chờ một chút rồi thử lại",
 "服务端内部错误 (HTTP 500)，请稍后重试或查看服务器日志": "Lỗi nội bộ server (HTTP 500); thử lại sau hoặc xem log server",
 "服务返回网关错误 (HTTP 502)，请稍后重试；持续失败请查看服务器日志": "Lỗi cổng (HTTP 502); thử lại sau, nếu vẫn lỗi hãy xem log server",
 "服务暂时不可用 (HTTP 503)，可能正在重启或过载，请稍后重试": "Dịch vụ tạm thời không khả dụng (HTTP 503); có thể đang khởi động lại hoặc quá tải — thử lại sau",
 "网关超时 (HTTP 504)，上游处理时间过长，请稍后重试或调整反代超时设置": "Cổng hết thời gian chờ (HTTP 504); phía trên phản hồi quá lâu — thử lại sau hoặc tăng timeout của reverse proxy",
 "从未": "Chưa bao giờ",
 "已复制": "Đã sao chép",
 "已复制到剪贴板": "Đã sao chép vào bộ nhớ tạm",
 "没有可复制的内容": "Không có gì để sao chép",
 "复制失败，请手动选中复制": "Sao chép thất bại; hãy bôi đen và sao chép thủ công",
 "（先在右上角填入 API Key，这里会生成完整命令）": "(Nhập API Key ở góc trên bên phải trước; lệnh đầy đủ sẽ hiện ở đây)",
 "隐藏": "Ẩn",
 "读取中…": "Đang tải…",
 "（扩展目录为空，请检查部署）": "(Thư mục tiện ích trống; kiểm tra lại bản cài)",
 "、": ",",
 "重新生成 API Key？\n\n旧 Key 会立即失效，已经接入的下游项目必须同步更新，否则会报 401。": "Tạo lại API Key?\\n\\nKey cũ sẽ hết hiệu lực ngay; các dự án đang dùng key cũ phải cập nhật, nếu không sẽ bị lỗi 401.",
 "已生成新 Key 并立即生效，本页已自动更新": "Đã tạo key mới và có hiệu lực ngay; trang này đã được cập nhật",
 "未查": "Chưa kiểm tra",
 "还没查过。点「操作」里的「额度」实时查询": "Chưa kiểm tra. Bấm \"Lượt dùng\" ở cột Thao tác để tra trực tiếp",
 "额度数据已超过 1 小时，需重新查询": "Dữ liệu lượt dùng đã cũ hơn 1 giờ; hãy kiểm tra lại",
 "查询中…": "Đang kiểm tra…",
 "设置面板里没有读到额度数据（可能是页面结构变了）": "Không thấy dữ liệu lượt dùng trong trang cài đặt (có thể giao diện Muse đã thay đổi)",
 "未知": "Không rõ",
 "未记录有效期": "Chưa ghi nhận hạn dùng",
 "已过期": "Đã hết hạn",
 "的有效期不足 12 小时。muse.ai 的会话约 2 天到期且不会因使用而延长，建议现在重新登录一次，避免生成时突然失败。": "sẽ hết hạn trong chưa đầy 12 giờ. Phiên muse.ai hết hạn sau khoảng 2 ngày và không được gia hạn khi dùng; hãy đăng nhập lại ngay để tránh lỗi giữa chừng khi đang tạo.",
 "还没有账号。去「获取 Cookie」页签按三步导入一个": "Chưa có tài khoản. Vào tab \"Lấy cookie\" và nhập tài khoản trong ba bước",
 "● 可用": "● Tốt",
 "● 异常": "● Lỗi",
 "○ 未检测": "○ Chưa kiểm tra",
 "缺少核心 cookie，无法生成": "Thiếu cookie chính; không thể tạo",
 "缺核心": "Thiếu cookie chính",
 "开": "Bật",
 "关": "Tắt",
 "测试": "Kiểm tra",
 "保活": "Giữ phiên",
 "静默刷新会话令牌与有效期": "Làm mới token phiên và hạn dùng trong nền",
 "禁用": "Tắt",
 "改名": "Đổi tên",
 "更新Cookie": "Cập nhật cookie",
 "删除": "Xoá",
 "🔑 请先在右上角填入 API Key 并点「保存」": "🔑 Nhập API Key ở góc trên bên phải và bấm \"Lưu\" trước",
 "请先粘贴 Cookie": "Hãy dán cookie trước",
 "正在真实打开 muse.ai 校验会话…": "Đang mở muse.ai để kiểm tra phiên…",
 "正在为该账号执行会话静默续期…": "Đang gia hạn phiên ngầm cho tài khoản này…",
 "✓ 账号保活成功，新到期时间已更新": "✓ Giữ phiên thành công; đã cập nhật hạn mới",
 "未知错误": "lỗi không xác định",
 "保活执行中…": "Đang giữ phiên…",
 "正在唤醒无头浏览器，为账号池执行静默续期与保活…": "Đang đánh thức trình duyệt ẩn để gia hạn ngầm và giữ phiên cho kho tài khoản…",
 "保活任务正在后台运行中，请稍候查看": "Đã có tác vụ giữ phiên đang chạy nền; lát nữa xem lại",
 "已启用": "Đã bật",
 "新的账号标签：": "Tên mới cho tài khoản:",
 "标签已更新": "Đã đổi tên",
 "粘贴该账号最新的 Cookie 字符串：": "Dán chuỗi cookie mới nhất của tài khoản này:",
 "已删除": "Đã xoá",
 "暂无任务记录": "Chưa có tác vụ nào",
 "查看结果": "Xem kết quả",
 "视频": "Video",
 "图片": "Ảnh",
 "删": "Xoá",
 "确定清空全部任务记录？（已生成的媒体文件不会被删除）": "Xoá toàn bộ lịch sử tác vụ? (File media đã tạo không bị xoá)",
 "取消全选": "Bỏ chọn tất cả",
 "删除成功": "Đã xoá",
 "文件不存在或已被删除": "File không tồn tại hoặc đã bị xoá",
 "请先选择要删除的媒体文件": "Hãy chọn file media cần xoá trước",
 "删除中…": "Đang xoá…",
 "还没有生成任何媒体文件": "Chưa có file media nào",
 "勾选以批量操作": "Chọn để thao tác hàng loạt",
 "打开": "Mở",
 "下载": "Tải về",
 "请输入提示词": "Hãy nhập prompt",
 "生成中…": "Đang tạo…",
 "正在提交图片任务，生成期间会持续查询状态…": "Đang gửi tác vụ tạo ảnh; trạng thái sẽ được cập nhật trong lúc tạo…",
 "等待超过 15 分钟，请在任务记录查看结果，勿重复提交": "Đã chờ hơn 15 phút; xem kết quả ở tab Tác vụ, đừng gửi lại",
 "图片生成失败": "Tạo ảnh thất bại",
 "状态查询暂时失败，请在任务记录查看，勿重复提交": "Tạm thời không lấy được trạng thái; xem tab Tác vụ, đừng gửi lại",
 "✓ 生成成功": "✓ Tạo thành công",
 "✗ 生成失败": "✗ Tạo thất bại",
 "正在创建视频任务…": "Đang tạo tác vụ video…",
 "✗ 创建任务失败": "✗ Tạo tác vụ thất bại",
 "旧版": "cũ",
 "最新": "mới nhất",
 "最新仓库提交：": "Commit mới nhất của kho:",
 "性能优化与功能更新": "Cải thiện hiệu năng và cập nhật tính năng",
 "· 点击右侧「⚡ 一键在线升级并重启」即可自动拉取更新（保留本地配置与账号数据）。": "· Bấm \"⚡ Nâng cấp trực tuyến & khởi động lại\" bên phải để tự kéo bản cập nhật (giữ nguyên cấu hình và dữ liệu tài khoản).",
 "点击顶部一键升级": "bấm nâng cấp một chạm ở đầu trang",
 "当前已部署版本：": "Đang chạy bản:",
 "（Commit:": " (Commit:",
 "） · GitHub 官方仓库最新：": ") · Mới nhất trên kho GitHub chính thức:",
 "）": ")",
 "📜 官方仓库最近提交动态：": "📜 Các commit gần đây của kho chính thức:",
 "暂无提交记录": "Chưa có commit",
 "🔔 检测到新版本更新！": "🔔 Đã có phiên bản mới!",
 "✓ 当前已是官方仓库最新版本": "✓ Bạn đang dùng bản mới nhất của kho chính thức",
 "待鉴权": "Chờ xác thực",
 "确定立即从 GitHub 官方仓库 (czg86389-hub/muse2api) 拉取最新代码并自动重启服务吗？\n\n（注：本地 .env 密钥、账号池 Cookie 和已生成的媒体文件均会自动保留，不受任何影响）": "Kéo code mới nhất từ kho GitHub chính thức (czg86389-hub/muse2api) và khởi động lại dịch vụ ngay?\\n\\n(Lưu ý: key trong .env, cookie kho tài khoản và file media đã tạo được giữ nguyên, không bị ảnh hưởng)",
 "正在在线更新…": "Đang cập nhật…",
 "更新完成": "Cập nhật xong",
 "正常": "OK",
 "运行中": "Đang chạy",
 "空闲": "Rảnh",
 "待登录": "Cần đăng nhập",
 "等待空闲账号超时，当前所有账号均处于繁忙中": "Hết thời gian chờ tài khoản rảnh; tất cả tài khoản đang bận",
 "没有可用账号，请先在管理页面导入 cookie": "Không có tài khoản khả dụng; hãy nhập cookie ở trang quản trị trước",
 "缺少 Authorization: Bearer <key>": "Thiếu Authorization: Bearer <key>",
 "API key 无效": "API key không hợp lệ",
 "等待浏览器队列超时，请稍后重试": "Hết thời gian chờ hàng đợi trình duyệt; thử lại sau",
 "任务总等待时限已到，停止重试": "Vượt tổng thời gian chờ của tác vụ; dừng thử lại",
 "image task 不存在": "Không tìm thấy tác vụ ảnh",
 "task 不存在": "Không tìm thấy tác vụ",
 "messages 为空": "messages đang trống",
 "input 为空": "input đang trống",
 "非法文件名": "Tên file không hợp lệ",
 "文件不存在": "Không tìm thấy file",
 "未解析到任何 cookie，请检查格式": "Không đọc được cookie nào; kiểm tra lại định dạng",
 "未解析到 cookie": "Không đọc được cookie nào",
 "账号不存在": "Không tìm thấy tài khoản",
 "该账号没有 cookie": "Tài khoản này chưa có cookie",
 "没有可用账号": "Không có tài khoản khả dụng",
 "额度面板未读到有效数据；旧缓存未覆盖": "Trang lượt dùng không trả dữ liệu hợp lệ; giữ bộ nhớ đệm cũ",
 "会话有效": "Phiên hợp lệ",
 "会话有效；额度读取失败": "Phiên hợp lệ; đọc lượt dùng thất bại",
 "会话有效，可正常生成": "Phiên hợp lệ; có thể tạo bình thường",
 "已更新 cookie": "Đã cập nhật cookie",
 "已生成新 Key 并立即生效；旧 Key 已失效，请更新下游项目": "Đã tạo key mới, có hiệu lực ngay; key cũ đã vô hiệu, hãy cập nhật các dự án đang dùng",
 "助手脚本缺失": "Thiếu script hỗ trợ",
 "扩展目录缺失": "Thiếu thư mục tiện ích",
 "任务不存在": "Không tìm thấy tác vụ",
 "names 必须是文件名数组": "names phải là mảng tên file",
 "账号无有效 cookie": "Tài khoản không có cookie hợp lệ",
 "会话充足且近期已保活": "Phiên còn nhiều thời gian và vừa được giữ phiên gần đây",
 "保活任务正在执行中，请稍候": "Đang có tác vụ giữ phiên chạy; vui lòng chờ",
 "已成功提交并推送到 GitHub 仓库": "Đã commit và đẩy lên kho GitHub thành công",
 "服务重启中断了任务，请重新提交": "Tác vụ bị ngắt do dịch vụ khởi động lại; hãy gửi lại",
 "会话认证失败 (/api/session HTTP 401)，请在官网确认登录后重新导入 cookie": "Xác thực phiên thất bại (/api/session HTTP 401); kiểm tra đã đăng nhập trên trang chính thức rồi nhập lại cookie",
 "/api/session HTTP 200 返回非 JSON；会话状态未确认": "/api/session HTTP 200 nhưng không trả JSON; chưa xác nhận được trạng thái phiên",
 "/api/session HTTP 200 未返回 assigned 会话；请在官网检查账号/工作区状态": "/api/session HTTP 200 nhưng không cấp phiên; kiểm tra trạng thái tài khoản/workspace trên trang chính thức",
 "页面网关连接超时 (Connecting...)，正在自动切换账号": "Kết nối cổng trang bị quá thời gian (Connecting...), đang tự chuyển tài khoản",
 "会话已被 muse.ai 登出（可能被其它登录挤掉或触发风控），请用浏览器扩展重新导入 cookie": "Phiên đã bị muse.ai đăng xuất (có thể do đăng nhập nơi khác hoặc bị kiểm soát rủi ro); hãy nhập lại cookie bằng tiện ích trình duyệt",
 "muse.ai 页面加载超时（未出现聊天输入框），请检查服务器网络后重试；未确认会话失效": "Tải trang muse.ai quá thời gian (không thấy ô chat); kiểm tra mạng server rồi thử lại. Chưa chắc phiên đã hỏng",
 "找不到设置入口（Settings／設定／设置）": "Không tìm thấy mục Cài đặt (Settings / 設定 / 设置)",
 "设置菜单未出现可识别的设置项": "Menu cài đặt không có mục Settings nhận diện được",
 "额度面板未读到有效用量；旧缓存未覆盖": "Không đọc được lượt dùng hợp lệ từ trang lượt dùng; giữ nguyên bộ nhớ đệm cũ",
 "找不到聊天输入框": "Không tìm thấy ô nhập chat",
 "客户端已断开连接，终止生成任务": "Client đã ngắt kết nối, huỷ tác vụ tạo",
 "账号额度不足": "Tài khoản đã hết lượt",
 "提示词未成功送达后端（Still sending / Delivery not confirmed），终止等待并重试": "Prompt chưa tới được backend (Still sending / chưa xác nhận gửi), dừng chờ và thử lại",
 "云端 VM 连接超时 (Still sending)": "Kết nối VM đám mây quá thời gian (Still sending)",
 "等待助手首字响应超时": "Quá thời gian chờ chữ đầu tiên của câu trả lời",
 "等待助手回复超时": "Quá thời gian chờ câu trả lời",
 "参考图读取失败，已停止生成": "Đọc ảnh tham chiếu thất bại, đã dừng tạo",
 "附加参考图失败，已停止生成": "Đính kèm ảnh tham chiếu thất bại, đã dừng tạo",
 "参考图上传未确认，已停止生成": "Chưa xác nhận tải ảnh tham chiếu lên, đã dừng tạo",
 "任务准备超时，已停止发送": "Chuẩn bị tác vụ quá thời gian, đã dừng gửi",
 "提示词发送未确认，已停止生成": "Chưa xác nhận gửi prompt, đã dừng tạo",
 "等待生成超时，未出现新的生成结果": "Quá thời gian chờ tạo, không có kết quả mới",
 "已生成但未能取回文件": "Đã tạo xong nhưng không lấy được file",
 "免费计划": "Miễn phí",
 "免費計劃": "Miễn phí",
 "免费方案": "Miễn phí",
 "免費方案": "Miễn phí",
 "✓ 会话有效，可正常生成": "✓ Phiên hợp lệ; có thể tạo bình thường",
 "✗ 保活失败: 未知错误": "✗ Giữ phiên thất bại: lỗi không xác định"
};
const I18N_VI_HTML = {
 "extension-upgrade-notice": "<b>Quan trọng: nâng cấp tiện ích lên 1.0.3 thủ công</b><br>Cập nhật dịch vụ không tự cập nhật tiện ích đã nạp dạng giải nén. Thay file trong thư mục cũ rồi bấm Tải lại ở <code>chrome://extensions</code> hoặc <code>edge://extensions</code>, làm riêng cho từng hồ sơ trình duyệt.<br><a href=\"/admin/extension\">Tải tiện ích 1.0.3</a>; nâng userscript lên 1.1.2.",
 "repo-status-desc": "Đang so sánh bản trên máy với bản mới nhất trên kho GitHub chính thức… (nâng cấp trực tuyến giữ nguyên key trong <code>.env</code> và dữ liệu kho tài khoản, media trong <code>data/</code>)",
 "auth-banner": "<b>Nhập API Key trước để trang tải được dữ liệu</b><br><span style=\"color:var(--muted)\">API Key là \"mật khẩu truy cập\" riêng của dịch vụ này, ngăn người khác dùng lượt tài khoản Muse của bạn. Nó <b style=\"color:var(--text)\">không phải</b> mật khẩu Muse, mà là chuỗi ngẫu nhiên tạo lúc cài đặt (bắt đầu bằng <code>m2a_</code>, nằm trong file <code>.env</code>).<br>Dán vào ô ở góc trên bên phải rồi bấm \"Lưu\". Trình duyệt sẽ nhớ, lần sau không cần nhập lại.</span>",
 "model-names-hint": "Tên model: <code>muse-spark</code> (chat/code), <code>muse-image</code> (ảnh), <code>muse-video</code> (video). Xem ví dụ đầy đủ ở tab \"Tài liệu tích hợp\".",
 "add-account-hint": "Sao chép chuỗi cookie <b>muse.ai</b> từ trình duyệt và dán vào đây. Cookie bắt buộc: <code>hatch_sess</code>. <code>hatch_vml</code> là token workspace tuỳ chọn, thiếu vẫn nhập được. Nhập hàng loạt: mỗi dòng một tài khoản theo dạng <code>tên | chuỗi cookie</code> (tên có thể bỏ trống).",
 "keepalive-hint": "Hệ thống <b>tự giữ phiên ngầm mỗi 30 phút</b> và <b>xoay vòng đều nhiều tài khoản (LRU)</b>. Nút \"Kiểm tra\" sẽ mở muse.ai thật để xác minh phiên.",
 "ext-why-hint": "Một tiện ích trình duyệt nhỏ giúp đồng bộ <b>phiên đăng nhập muse.ai bạn đang có trên máy</b>. Không cần Python, không cần terminal, không cần gõ lệnh.<br><b>Vì sao phải dùng tiện ích</b>: cookie phiên đăng nhập của muse.ai được đánh dấu <code>httpOnly</code>, nên script trên trang (gõ <code>document.cookie</code> trong F12, bookmarklet) không đọc được. Chỉ API <code>cookies</code> của tiện ích mới đọc được.",
 "ext-unzip-hint": "Giải nén vào một thư mục bạn sẽ không xoá, ví dụ <code>D:\\muse2api-extension</code>.",
 "ext-load-steps": "<li>Gõ <code>chrome://extensions</code> vào thanh địa chỉ rồi Enter</li><li>Bật công tắc <b>Chế độ dành cho nhà phát triển</b> (Developer mode) ở góc trên bên phải</li><li>Bấm <b>Tải tiện ích đã giải nén</b> (Load unpacked) ở góc trên bên trái</li><li>Chọn <b>thư mục</b> đã giải nén ở bước 1 (không chọn một file bên trong)</li>",
 "ext-login-hint": "Mở <code>https://muse.ai/</code> trên trình duyệt này và đăng nhập (tới khi thấy màn hình chat), rồi bấm biểu tượng tiện ích: chỉ cần gõ tên tài khoản (bỏ trống cũng được) và bấm \"Đọc và nhập\". Muốn thêm tài khoản khác: đăng xuất, đăng nhập tài khoản tiếp theo rồi bấm tiện ích lần nữa.",
 "manual-copy-hint": "Nếu không muốn cài tiện ích, bạn có thể tự sao chép chuỗi cookie. Quan trọng là dùng <b>request header trong tab \"Network\"</b>, không dùng Console: dòng <code>cookie:</code> của request header <b>có cả cookie httpOnly</b>, Console không đọc được.",
 "manual-copy-steps": "<li>Mở và đăng nhập <code>https://muse.ai/</code> trên trình duyệt của bạn, ở lại màn hình chat</li><li>Bấm <kbd>F12</kbd> mở công cụ nhà phát triển, chuyển sang tab <b>Network</b></li><li>Bấm <kbd>F5</kbd> tải lại trang để danh sách request hiện ra</li><li>Bấm <b>một request bất kỳ của muse.ai</b> trong danh sách (cái đầu tiên cũng được)</li><li>Bên phải tìm <b>Headers</b> → kéo xuống <b>Request Headers</b></li><li>Tìm dòng bắt đầu bằng <code>cookie:</code> và <b>sao chép toàn bộ chuỗi sau dấu hai chấm</b> (từ <code>hatch_sess=</code> tới cuối dòng)</li><li>Dán vào ô ở \"Cách 3\" bên dưới và bấm Nhập</li>",
 "manual-copy-warn": "Lưu ý: dùng dòng <code>cookie:</code> trong <b>request header</b>, không dùng \"response header\". <code>set-cookie</code> trong response header chỉ có một phần cookie nên sẽ bị thiếu.",
 "cli-script-hint": "Nếu thích dòng lệnh, hoặc muốn đăng nhập bằng một trình duyệt riêng (không đụng tới trình duyệt hằng ngày), hãy dùng script này. Script chỉ dùng thư viện chuẩn của Python, <b>không cần cài gì bằng pip</b>.",
 "vml-role": "Token workspace tuỳ chọn; <b>không bắt buộc khi nhập</b>",
 "lifetime-hint": "Phiên còn hiệu lực hay không do Muse xác thực. hatch_vml là token workspace tuỳ chọn, có thể không có hoặc được cấp lại; thiếu hay hết hạn riêng nó không chứng tỏ đăng nhập đã hỏng. Hãy kiểm tra tài khoản sau khi nhập. Khi Muse trả HTTP 401 thì đăng nhập và nhập lại.",
 "docs-intro": "API theo chuẩn OpenAI; dự án khác chỉ cần đổi <code>base_url</code> và <code>api_key</code>.<br>BASE URL: <code id=\"dBase\">—</code>",
 "models-hint": "Ba model này là khả năng thật của dòng Muse: <b>Muse Spark</b> (ngôn ngữ / code), <b>Muse Image</b> (ảnh), <b>Muse Video</b> (video). Web muse.ai là agent tự định tuyến, giao diện không có chỗ chọn model, nên trường <code>model</code> chỉ để tương thích: các tên phổ biến như <code>gpt-4o</code>, <code>claude-sonnet-4</code>, <code>dall-e-3</code> được tự ánh xạ sang khả năng tương ứng.",
 "auth-hint": "Trừ <code>/healthz</code>, <code>/readyz</code> và <code>/v1/media/*</code>, mọi endpoint đều cần <code>Authorization: Bearer &lt;API Key&gt;</code>. API Key cấu hình ở <code>MUSE2API_KEY</code> trong file <code>.env</code> của server.",
 "model-alias-hint": "<b>Tên model nào cũng được</b>: các tên phổ biến (<code>gpt-4o</code>, <code>gpt-5</code>, <code>claude-sonnet-4</code>, <code>deepseek-chat</code>, <code>gemini-2.5-pro</code>…) được tự ánh xạ sang khả năng tương ứng; tên lạ thì giữ nguyên. Dù sao muse.ai cũng tự định tuyến nên kết quả như nhau.",
 "tool-calls-hint": "<b>Về giới hạn \"gọi công cụ\" (quan trọng, đã thử nghiệm):</b><br>Trợ lý web của muse.ai có chính sách từ chối \"xuất JSON gọi công cụ giả\". Đã thử ba kiểu prompt khác nhau về cách viết và vị trí, đều thất bại.<br>Vì vậy: <b>chế độ agent tự động</b> dựa vào <code>tool_calls</code> (đọc/ghi file, chạy lệnh…) không hỗ trợ được; còn mọi kiểu dùng <b>hỏi–đáp</b> (chat, code, giải thích, dịch, tóm tắt, ảnh, video) <b>đều dùng được</b>.<br>Nếu ứng dụng vẫn gửi trường <code>tools</code>, API không báo lỗi mà bỏ qua khai báo công cụ và trả lời như chat thường.",
 "col-enabled": "Đã bật"
};
const I18N_VI_PATTERNS = ([
 [
  "账号代理请求失败 \\((.*?)\\)；请检查代理连接或认证，未回退直连",
  "Request qua proxy của tài khoản thất bại ($1); kiểm tra kết nối hoặc tài khoản proxy. Không tự chuyển sang kết nối trực tiếp"
 ],
 [
  "经账号代理唤醒或确认 VM 失败 \\((.*?)\\)；未回退直连",
  "Đánh thức hoặc kiểm tra VM qua proxy của tài khoản thất bại ($1); không tự chuyển sang kết nối trực tiếp"
 ],
 [
  "代理异常: (.*)",
  "Lỗi proxy: $1"
 ],
 [
  "出口 IP：(.*)",
  "IP ra: $1"
 ],
 [
  "工作区状态：(.*)",
  "Trạng thái workspace: $1"
 ],
 [
  "(\\d+) 秒前",
  "$1 giây trước"
 ],
 [
  "(\\d+) 分钟前",
  "$1 phút trước"
 ],
 [
  "(\\d+) 小时前",
  "$1 giờ trước"
 ],
 [
  "(\\d+) 天前",
  "$1 ngày trước"
 ],
 [
  "查询 (\\d+) 秒前",
  "kiểm tra $1 giây trước"
 ],
 [
  "查询 (\\d+) 分钟前",
  "kiểm tra $1 phút trước"
 ],
 [
  "查询 (\\d+) 小时前",
  "kiểm tra $1 giờ trước"
 ],
 [
  "查询 (\\d+) 天前",
  "kiểm tra $1 ngày trước"
 ],
 [
  "服务返回了无法解析的响应 \\(HTTP (\\d+)\\)，请稍后重试或查看服务器日志",
  "Server trả về phản hồi không đọc được (HTTP $1); thử lại sau hoặc xem log server"
 ],
 [
  "(python get_muse_cookie\\.py .*--key )你的API_KEY( .*)",
  "$1YOUR_API_KEY$2"
 ],
 [
  "包含 (\\d+) 个文件：",
  "Gồm $1 file:"
 ],
 [
  "计划：(.*)",
  "Gói: $1"
 ],
 [
  "周限额重置：(.*)",
  "Hạn mức tuần đặt lại lúc: $1"
 ],
 [
  "周用量：已用 (.*)%",
  "Đã dùng $1% hạn mức tuần"
 ],
 [
  "额外代币：剩 (.*)（已用 (.*)%）",
  "Token thêm: còn $1 (đã dùng $2%)"
 ],
 [
  "查询时间：(.*)",
  "Kiểm tra lúc: $1"
 ],
 [
  "(.*) · 已用 ([\\d.?]+)%",
  "$1 · đã dùng $2%"
 ],
 [
  "额度：(.*?)，周用量已用 (.*?)%，额外剩 (.*)",
  "Lượt dùng: $1, đã dùng $2% hạn mức tuần, token thêm còn $3"
 ],
 [
  "额度：(.*?)，周用量已用 (.*?)%",
  "Lượt dùng: $1, đã dùng $2% hạn mức tuần"
 ],
 [
  "已于 (.*?) 过期（按 hatch_vml 约 2 天寿命推算，未取到精确 expires）",
  "Đã hết hạn lúc $1 (ước tính theo thời hạn ~2 ngày của hatch_vml; không có hạn chính xác)"
 ],
 [
  "已于 (.*?) 过期（hatch_vml 实测到期时间）",
  "Đã hết hạn lúc $1 (hạn hatch_vml đo thực tế)"
 ],
 [
  "到期时间：(.*?)（按 hatch_vml 约 2 天寿命推算，未取到精确 expires）",
  "Hết hạn lúc: $1 (ước tính theo thời hạn ~2 ngày của hatch_vml; không có hạn chính xác)"
 ],
 [
  "到期时间：(.*?)（hatch_vml 实测到期时间）",
  "Hết hạn lúc: $1 (hạn hatch_vml đo thực tế)"
 ],
 [
  "剩 ([\\d.]+) 天",
  "còn $1 ngày"
 ],
 [
  "剩 (\\d+) 小时",
  "còn $1 giờ"
 ],
 [
  "(\\d+) 个账号已过期",
  "$1 tài khoản đã hết hạn"
 ],
 [
  "，另有 (\\d+) 个即将过期（(.*)）。过期的账号无法生成，请重新登录一次（约 30 秒）。",
  ", thêm $1 tài khoản sắp hết hạn ($2). Tài khoản hết hạn không tạo được; hãy đăng nhập lại (khoảng 30 giây)."
 ],
 [
  "，(.*)。过期的账号无法生成，请重新登录一次（约 30 秒）。",
  ", $1. Tài khoản hết hạn không tạo được; hãy đăng nhập lại (khoảng 30 giây)."
 ],
 [
  "成功导入 (\\d+) 个账号",
  "Đã nhập $1 tài khoản"
 ],
 [
  "([✓✗] )(.*?)；额度读取失败：(.*)",
  "$1$2; đọc lượt dùng thất bại: $3"
 ],
 [
  "([✓✗] )(.*?)；额度已刷新：(.*?)%",
  "$1$2; đã làm mới lượt dùng: $3%"
 ],
 [
  "✗ 保活失败: (.*)",
  "✗ Giữ phiên thất bại: $1"
 ],
 [
  "✓ 成功保活 (\\d+) 个账号，跳过 (\\d+) 个",
  "✓ Đã giữ phiên $1 tài khoản, bỏ qua $2"
 ],
 [
  "Cookie 已更新（(\\d+) 条）",
  "Đã cập nhật cookie ($1)"
 ],
 [
  "确定删除账号「(.*)」？此操作不可撤销。",
  "Xoá tài khoản \"$1\"? Không thể hoàn tác."
 ],
 [
  "已清空 (\\d+) 条记录",
  "Đã xoá $1 bản ghi"
 ],
 [
  "确定要删除媒体文件「(.*)」？此操作无法撤销。",
  "Xoá file media \"$1\"? Không thể hoàn tác."
 ],
 [
  "确定要永久删除选中的 (\\d+) 个媒体文件？此操作无法撤销。",
  "Xoá vĩnh viễn $1 file media đã chọn? Không thể hoàn tác."
 ],
 [
  "已成功删除 (\\d+) 个文件",
  "Đã xoá $1 file"
 ],
 [
  "读取失败：(.*)",
  "Tải thất bại: $1"
 ],
 [
  "生成失败：(.*)",
  "Tạo thất bại: $1"
 ],
 [
  "额度查询失败：(.*)",
  "Tra lượt dùng thất bại: $1"
 ],
 [
  "加载失败：(.*)",
  "Tải thất bại: $1"
 ],
 [
  "导入失败：(.*)",
  "Nhập thất bại: $1"
 ],
 [
  "测试失败：(.*)",
  "Kiểm tra thất bại: $1"
 ],
 [
  "保活执行失败：(.*)",
  "Giữ phiên thất bại: $1"
 ],
 [
  "保活失败：(.*)",
  "Giữ phiên thất bại: $1"
 ],
 [
  "操作失败：(.*)",
  "Thao tác thất bại: $1"
 ],
 [
  "改名失败：(.*)",
  "Đổi tên thất bại: $1"
 ],
 [
  "批量删除失败：(.*)",
  "Xoá hàng loạt thất bại: $1"
 ],
 [
  "删除失败：(.*)",
  "Xoá thất bại: $1"
 ],
 [
  "更新失败：(.*)",
  "Cập nhật thất bại: $1"
 ],
 [
  "清空失败：(.*)",
  "Xoá trắng thất bại: $1"
 ],
 [
  "在线更新失败：(.*)",
  "Cập nhật trực tuyến thất bại: $1"
 ],
 [
  "任务 (.*?) · (.*?) · 已等待 (\\d+) 秒",
  "Tác vụ $1 · $2 · đã chờ $3 giây"
 ],
 [
  "任务 (.*?) · 已等待 (\\d+)s（视频通常 60–120 秒）…",
  "Tác vụ $1 · đã chờ $2 giây (video thường mất 60–120 giây)…"
 ],
 [
  "🔔 发现新版本 (\\S+) \\((.*)\\)",
  "🔔 Có phiên bản mới $1 ($2)"
 ],
 [
  "发现新更新 \\((.*)\\)",
  "Có bản cập nhật ($1)"
 ],
 [
  "🔔 官方仓库发布了新更新 \\((.*?)\\)：(.*)",
  "🔔 Kho chính thức có bản cập nhật mới ($1): $2"
 ],
 [
  "✓ 已是最新 (\\S+) \\((.*)\\)",
  "✓ Đã mới nhất $1 ($2)"
 ],
 [
  "(.*) · 已是最新",
  "$1 · Đã mới nhất"
 ],
 [
  "✨ 当前版本核心特性 \\((.*)\\)：",
  "✨ Điểm chính của phiên bản này ($1):"
 ],
 [
  "✓ (.*)，服务正在重启，就绪后将自动刷新页面…",
  "✓ $1; dịch vụ đang khởi động lại, trang sẽ tự tải lại khi sẵn sàng…"
 ],
 [
  "(\\S+) \\((.*?)\\) → (\\S+) \\((.*?)\\)",
  "$1 ($2) → $3 ($4)"
 ],
 [
  "(.*) 等 (\\d+) 个",
  "$1 và tổng cộng $2"
 ],
 [
  "([✓✗] )(.*)",
  "$1$2"
 ],
 [
  "✓ 会话有效，可正常生成；额度已刷新：(.*?)%",
  "✓ Phiên hợp lệ; có thể tạo bình thường; đã làm mới lượt dùng: $1%"
 ],
 [
  "✓ 会话有效，可正常生成；额度读取失败：(.*)",
  "✓ Phiên hợp lệ; có thể tạo bình thường; đọc lượt dùng thất bại: $1"
 ],
 [
  "✓ 已成功更新至最新版本 (.+?) \\(([^()]*)\\)，服务正在重启，就绪后将自动刷新页面…",
  "✓ Đã cập nhật lên bản mới nhất $1 ($2); dịch vụ đang khởi động lại, trang sẽ tự tải lại khi sẵn sàng…"
 ],
 [
  "✗ 保活失败: (.*)",
  "✗ Giữ phiên thất bại: $1"
 ],
 [
  "指定账号 (.+?) 不存在或已禁用",
  "Tài khoản $1 không tồn tại hoặc đã bị tắt"
 ],
 [
  "请求参数校验失败：(.*)",
  "Tham số không hợp lệ: $1"
 ],
 [
  "会话正常 \\(VM: (.*?)\\)",
  "Phiên OK (VM: $1)"
 ],
 [
  "会话有效 · 自动保活 \\(VM: (.*?)\\)",
  "Phiên hợp lệ · tự giữ phiên (VM: $1)"
 ],
 [
  "任务异常: (.*)",
  "Lỗi tác vụ: $1"
 ],
 [
  "生成失败: (.*)",
  "Tạo thất bại: $1"
 ],
 [
  "助手超时: (.*)",
  "Trợ lý quá thời gian: $1"
 ],
 [
  "内部错误: (.*)",
  "Lỗi nội bộ: $1"
 ],
 [
  "缺少核心 cookie：(.*?)，该账号可能无法生成",
  "Thiếu cookie chính: $1; tài khoản này có thể không tạo được"
 ],
 [
  "(\\w+)；额度缓存未更新",
  "$1; chưa cập nhật bộ nhớ đệm lượt dùng"
 ],
 [
  "测试未确认（保留账号状态）: (.*)",
  "Kiểm tra chưa kết luận được (giữ nguyên trạng thái tài khoản): $1"
 ],
 [
  "保活认证失败: (.*)",
  "Xác thực khi giữ phiên thất bại: $1"
 ],
 [
  "保活未确认（保留账号状态）: (.*)",
  "Giữ phiên chưa kết luận được (giữ nguyên trạng thái tài khoản): $1"
 ],
 [
  "额度查询失败: (.*)",
  "Tra lượt dùng thất bại: $1"
 ],
 [
  "非法文件名: (.*)",
  "Tên file không hợp lệ: $1"
 ],
 [
  "删除失败: (.*)",
  "Xoá thất bại: $1"
 ],
 [
  "下载 GitHub 更新包失败 \\(HTTP (\\d+)\\)",
  "Tải gói cập nhật từ GitHub thất bại (HTTP $1)"
 ],
 [
  "已成功更新至最新版本 (.+?) \\(([^()]*)\\)",
  "Đã cập nhật lên bản mới nhất $1 ($2)"
 ],
 [
  "Git commit 失败: (.*)",
  "Git commit thất bại: $1"
 ],
 [
  "Git push 失败: (.*)",
  "Git push thất bại: $1"
 ],
 [
  "Chromium 启动失败: (.*)",
  "Khởi động Chromium thất bại: $1"
 ],
 [
  "/api/session 网络请求失败 \\((\\w+)\\)；请检查服务器网络/代理后重试",
  "Request /api/session lỗi mạng ($1); kiểm tra mạng/proxy của server rồi thử lại"
 ],
 [
  "/api/session HTTP (\\d+)：访问被拒绝，请检查服务器出口/地区/访问限制；不能据此判定 Cookie 失效",
  "/api/session HTTP $1: Bị từ chối truy cập; kiểm tra IP ra/khu vực/giới hạn truy cập của server. Không có nghĩa là cookie hỏng"
 ],
 [
  "/api/session HTTP (\\d+)：上游请求未成功，请稍后重试并检查服务器网络",
  "/api/session HTTP $1: Request lên Muse thất bại; thử lại sau và kiểm tra mạng server"
 ],
 [
  "模型未生成媒体，仅返回文本: (.*)",
  "Model không tạo media, chỉ trả về chữ: $1"
 ],
 [
  "未能取回生成结果: 未知",
  "Không lấy được kết quả tạo: không rõ"
 ],
 [
  "未能取回生成结果: 解析失败 (.*)",
  "Không lấy được kết quả tạo: lỗi phân tích $1"
 ],
 [
  "未能取回生成结果: (.*)",
  "Không lấy được kết quả tạo: $1"
 ],
 [
  "期望生成视频，但提取成品类型为图片 \\((.*?)\\)，拒绝以图片冒充视频交付",
  "Cần video nhưng kết quả lấy được là ảnh ($1); từ chối giao ảnh thay video"
 ],
 [
  "期望生成视频，但下载成品类型为图片 \\((.*?)\\)，拒绝以图片冒充视频交付",
  "Cần video nhưng file tải về là ảnh ($1); từ chối giao ảnh thay video"
 ],
 [
  "CDP (\\S+) 超时",
  "CDP $1 quá thời gian"
 ],
 [
  "✗ (.+)",
  "✗ $1"
 ]
]).map(([re, rep]) => [new RegExp('^' + re + '$', 's'), rep]);
/* Bổ sung: các câu bản gốc chưa có trong từ điển tiếng Anh */
Object.assign(I18N_VI, {
 "可选的网关路由缓存（不是登录必要项）": "Bộ nhớ đệm định tuyến cổng, tuỳ chọn (không cần cho đăng nhập)",
 "可选设备标识（匿名访客也有，不是登录凭证）": "ID thiết bị, tuỳ chọn (khách vãng lai cũng có; không phải thông tin đăng nhập)",
 "没有可用的生成账号，请检查账号池": "Không có tài khoản tạo khả dụng, hãy kiểm tra kho tài khoản",
});
