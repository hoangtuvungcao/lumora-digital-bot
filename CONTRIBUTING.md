# Đóng góp cho Lumora Digital Bot

Cảm ơn bạn đã giúp người dùng xây dựng cửa hàng trên [Lumora](https://getlumora.pages.dev/). Bạn có thể sửa lỗi, cải thiện hướng dẫn hoặc đề xuất tính năng qua issue và pull request trong kho này.

## Bắt đầu

1. Fork hoặc clone dự án, tạo nhánh cho thay đổi.
2. Tạo môi trường Python 3.11+ và cài `requirements.txt`.
3. Chạy `demo.py` để thử giao diện chat mà không cần tài khoản hoặc token.
4. Kiểm thử phần liên quan, sau đó chạy bộ test:

```bash
.venv/bin/python -m unittest discover -v
```

Để kiểm tra với runner thật trên Linux x86_64:

```bash
.venv/bin/python scripts/install_runner.py
RUN_REAL_RUNNER=1 .venv/bin/python -m unittest discover -v
```

## Khi sửa mã

- Giữ quy tắc phân quyền và quyền sở hữu đơn trong lớp `Store`, kể cả khi handler SDK đã kiểm tra.
- Dùng transaction cho thay đổi kho, trạng thái đơn và thông báo liên quan. Đảm bảo retry hoặc sự kiện lặp không tạo đơn, cấp mã hay duyệt giao dịch thêm lần nữa.
- Giữ snapshot của đơn đã đặt khi catalog hoặc cấu hình ngân hàng thay đổi.
- Chỉ dùng database và dữ liệu giả lập trong test. Giữ demo tách biệt với token và kho thật.
- Khi thay đổi cách lưu trữ, hỗ trợ nâng cấp dữ liệu cũ và kiểm thử việc bảo toàn đơn/kho.
- Mô tả rõ trigger lỗi, hành vi sau thay đổi và cách xác minh trong pull request.

Không cần thêm test chỉ để kiểm tra câu chữ của tài liệu. Với thay đổi logic đơn, kho, quyền hoặc thanh toán, thêm test cho hành vi có thể sai.

## Báo lỗi

Cho biết phiên bản Python, hệ điều hành, bước tái hiện, kết quả mong đợi và lỗi quan sát được. Dùng token giả và dữ liệu ví dụ. Không đăng `.env`, database, mã hàng thật, thông tin khách hoặc sao kê ngân hàng. Với lỗi lộ thông tin hay vượt quyền, dùng kênh báo cáo riêng ở tab **Security → Report a vulnerability** của kho này.

## Phạm vi giấy phép

Đóng góp cho mã nguồn bot theo [MIT](LICENSE). Giữ ghi nhận và tuân thủ giấy phép của tài nguyên bên thứ ba nếu bổ sung. Tài liệu SDK và các bản phân phối Lumora chính thức nằm tại [trang nhà phát triển](https://getlumora.pages.dev/developers/).
