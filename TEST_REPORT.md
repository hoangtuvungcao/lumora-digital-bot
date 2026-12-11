# Báo cáo kiểm thử Lumora Digital

Ngày chạy: **11/12/2026**, Linux x86_64, Python 3.12. SDK chính thức 1.1.0; binary Bot Runner từ release 1.0.10. Wheel SDK và runner đã đối chiếu SHA-256 với bản tải từ nguồn Lumora.

## Kết quả

```text
RUN_REAL_RUNNER=1 .venv/bin/python -W error::ResourceWarning -m unittest discover -q

Ran 65 tests in 9.443s
OK
```

Không có test bỏ qua trong lần chạy trên. `pip check` báo `No broken requirements found`; toàn bộ mã Python vượt kiểm tra biên dịch. Bộ kiểm thử dùng dữ liệu tạm, không cần token tài khoản thực.

| Nhóm | Số test | Nội dung được xác minh |
| --- | ---: | --- |
| Cửa hàng / SQLite | 35 | CRUD sản phẩm, kho trùng, giỏ, snapshot giá, coupon, giữ hàng, mua tranh mã cuối, checkout song song/lặp, rollback, hết hạn, quyền sở hữu, đối soát trùng, giao tự động/thủ công, hoàn tiền, hỗ trợ, outbox, ngân hàng lưu bền và nâng cấp schema |
| Tích hợp SDK | 18 | Dispatcher và serializer thật, lệnh/nút bấm mua hàng đến bàn giao, xác nhận hủy, phân quyền, chặn rò dữ liệu qua nhóm, phân trang, giới hạn tin/nút, chia nội dung Unicode lớn, lỗi gửi, chặn checkout thiếu ngân hàng và giữ snapshot tài khoản nhận tiền trên đơn cũ |
| Cấu hình | 5 | Biến môi trường, định dạng peer ID, thiếu thông tin, đọc `.env` không thực thi shell, cho phép quản trị cấu hình ngân hàng sau khi khởi động |
| Runner native | 1 | Khởi động runner thật, đồng bộ cấu hình bot, gửi/đọc tin đã lưu kèm nút, dừng và khởi động lại vẫn giữ danh tính |
| Vòng đời terminal / IDE | 6 | Nhận diện IDE cha, kiểm tra PID và thời điểm khởi tạo, không khởi chạy ngoài IDE, xác minh tiến trình con thật bị dừng khi bộ theo dõi phát hiện IDE đã đóng |

Test native dùng danh tính và database tạm riêng, tắt public directory/LAN/Nostr/DHT/UPnP. Chỉ gửi vào `s:me` của chính bot thử, không gửi cho tài khoản khác. Test tích hợp giả lập transport; không giả lập bộ điều phối SDK hoặc logic đơn hàng.

## Kiểm tra thủ công với Lumora

Ngoài test tự động, một phiên riêng đã được kết nối bằng token thật: runner in trạng thái online, người dùng nhận phản hồi `/whoami`, cấu hình admin rồi lưu ngân hàng thành công qua `/bank`. Phiên được dừng và khởi động lại bằng launcher terminal gắn với IDE.

Đây là xác minh bước kết nối và lệnh quản trị, chưa phải giao dịch mua hàng hoàn chỉnh. Chưa thực hiện chuyển tiền hoặc xác minh với ngân hàng. Token, danh tính bot, peer ID, cấu hình ngân hàng và dữ liệu của phiên này không được phát hành cùng mã nguồn.

## Giới hạn của kết quả

65/65 là tỷ lệ thành công của bộ kiểm thử nêu trên, **không phải bảo đảm 100% mọi tình huống vận hành**. Token thật, phản hồi `/whoami`, cấu hình admin và lưu ngân hàng bằng `/bank` đã được xác minh. Còn cần nhập hàng thật, thử đầy đủ các nút, đối soát thanh toán và bàn giao một đơn thực tế từ ứng dụng Lumora của người dùng.

Thanh toán và hoàn tiền hiện dựa vào quản trị viên kiểm tra/thực hiện ở ngân hàng, chưa có webhook đối soát tự động. Thông báo dùng cơ chế thử lại: có thể lặp nếu tiến trình dừng ngay sau khi gửi nhưng trước khi ghi nhận; việc trừ kho và duyệt giao dịch vẫn được chống lặp trong database.
