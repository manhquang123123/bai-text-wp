# Bài text + WordPress

Tool chạy trên Windows: cào bài text từ các Page Facebook khác, nhờ Muse viết thành bài WordPress, rồi đăng lại lên Page của bạn. Có AI Agent (Gemini) điều phối, chat qua web và Telegram.

## Cài và chạy

1. Tải về (nút **Code → Download ZIP**) và giải nén.
2. Bấm đúp `Chay_WebAppWindows.bat`. Lần đầu tự cài Python và thư viện, mất vài phút.
3. Tool mở trang web tại `http://127.0.0.1:5250`. Tự điền Page, token, key Gemini, WordPress và đăng nhập acc Muse trong tool.

Cần có Chrome hoặc Edge trên máy.

## Dữ liệu của bạn

Mọi thông tin riêng (Page, token, cookie, acc Muse, cài đặt) nằm trong thư mục `data/` cạnh thư mục `app`. Thư mục này **không nằm trong repo** và không bao giờ bị cập nhật ghi đè. Muốn chuyển máy thì chép cả thư mục `data/`.

## Cập nhật

Vào tab **Cài đặt → Cập nhật tool → Kiểm tra bản mới**. Tool chỉ thay mã chương trình, giữ nguyên `data/`, và lưu bản cũ ở `data/backups/`.

## Ghi nguồn

Thư mục `muse2api/` dựa trên dự án [czg86389-hub/muse2api](https://github.com/czg86389-hub/muse2api) (giấy phép MIT, xem `muse2api/LICENSE`), có chỉnh sửa.
