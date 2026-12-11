# Lumora Digital Bot

Biến cuộc trò chuyện **[Lumora](https://getlumora.pages.dev/)** thành cửa hàng Game, AI và dịch vụ số.

[Tải Lumora](https://getlumora.pages.dev/download/) · [Tạo bot Lumora](https://getlumora.pages.dev/developers/) · [Hướng dẫn đầy đủ](docs/HUONG_DAN.md) · [English](README.en.md)

[![Tests](https://github.com/hoangtuvungcao/lumora-digital-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/hoangtuvungcao/lumora-digital-bot/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Khách xem sản phẩm, thêm vào giỏ, đặt đơn và nhận hàng ngay trong Lumora. Chủ shop quản lý giá, kho mã, thanh toán và hỗ trợ qua các lệnh chat. Bot dùng SDK Lumora chính thức, Python và SQLite, chạy trên máy của bạn mà không cần website bán hàng riêng.

## Bắt đầu từ Lumora

1. **[Tải ứng dụng Lumora](https://getlumora.pages.dev/download/)** cho thiết bị của bạn.
2. Mở **Xưởng Bot** trong Lumora, gửi `/newbot` để tạo bot riêng.
3. Cài dự án này, cấu hình token và bắt đầu quản lý cửa hàng trong chat.

Mới tìm hiểu về bot? Xem **[hướng dẫn chính thức của Lumora](https://getlumora.pages.dev/developers/quickstart/)**. Bạn có thể chạy demo bên dưới trước khi tạo tài khoản hoặc token.

## Có thể bán gì?

| Danh mục | Ví dụ | Cách bàn giao |
| --- | --- | --- |
| Game | Mã nạp, gift card, mã kích hoạt | Cấp mã từ kho sau khi shop xác nhận thanh toán |
| AI | Tư vấn công cụ, thiết lập workflow, hướng dẫn sử dụng | Shop đặt lịch và bàn giao qua bot |
| Dịch vụ số | Thiết kế banner, cài đặt phần mềm, hỗ trợ kỹ thuật | Shop xử lý theo phạm vi đã thống nhất |

Sản phẩm và giá đi kèm là ví dụ để tùy chỉnh. Lần chạy thật đầu tiên tạo danh mục đang ẩn và không nạp mã demo vào kho thật.

## Từ xem hàng đến giao hàng

Khách gửi `/shop`, chọn hàng và kiểm tra `/cart`. Khi xác nhận đặt đơn, bot giữ mã trong kho và cung cấp hướng dẫn chuyển khoản. Khách báo đã chuyển tiền; chủ shop đối chiếu ngân hàng rồi duyệt. Bot cấp mã hoặc chờ shop bàn giao dịch vụ. Khách dùng `/orders` để theo dõi và xem lại hàng đã nhận.

- Menu nút bấm, giỏ hàng, mã giảm giá và lịch sử đơn.
- Giữ kho khi đặt đơn; trả mã chưa giao khi đơn hết hạn hoặc bị hủy.
- Chống tạo đơn lặp từ cùng giỏ và chống dùng một mã giao dịch cho hai đơn.
- Phân quyền quản trị, cấu hình ngân hàng bằng `/bank`, hỗ trợ khách và ghi nhận hoàn tiền.
- Lưu thông báo để thử gửi lại khi lỗi; chia nội dung dài theo giới hạn Lumora.
- Chạy trong terminal; có launcher trên Linux để đóng VS Code là dừng bot.

**Thanh toán hiện được shop đối soát thủ công.** Nút “Đã chuyển khoản” là thông báo của khách; chỉ lệnh duyệt của quản trị viên mới xác nhận thanh toán. Bot chưa tích hợp webhook ngân hàng và không tự chuyển tiền hoàn.

## Chạy demo không cần token

Cần Python 3.11+, Git và kết nối Internet để cài SDK. Ví dụ trên Linux/macOS:

```bash
git clone https://github.com/hoangtuvungcao/lumora-digital-bot.git
cd lumora-digital-bot
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python demo.py
```

Nhập `/start` hoặc `/buy steam100 1`, rồi nhập số để bấm nút. Dùng `:admin` / `:buyer` để đổi vai và `:quit` để thoát. Demo chạy cục bộ, dùng tiền/mã giả lập và tự xóa dữ liệu khi kết thúc.

Trên Windows dùng `py -m venv .venv`, sau đó thay `.venv/bin/python` bằng `.venv\Scripts\python.exe`.

## Chạy bot thật

Theo **[hướng dẫn cài đặt và mở bán](docs/HUONG_DAN.md)** để tải Bot Runner, tạo `.env`, lấy peer ID quản trị và thêm hàng thật. Runner được tải từ bản phát hành Lumora và kiểm tra SHA-256; không được đóng gói trong kho mã này.

Sau khi hoàn tất cấu hình, chạy trong terminal:

```bash
.venv/bin/python bot.py --check
.venv/bin/python bot.py
```

Trong terminal tích hợp của VS Code / Antigravity trên Linux, dùng lệnh sau nếu muốn bot dừng khi đóng IDE:

```bash
.venv/bin/python run_terminal.py
```

Bot hoạt động khi tiến trình đang chạy và máy có mạng. Dừng bằng Ctrl+C. Mỗi token chỉ chạy một phiên; không có dịch vụ hệ thống hoặc tác vụ tự khởi động được cài thêm.

## Tài liệu

| Bạn muốn… | Đọc tại đây |
| --- | --- |
| Cài đặt, cấu hình admin/ngân hàng, mở bán | [Hướng dẫn tiếng Việt](docs/HUONG_DAN.md) |
| Set up the bot in English | [English quickstart](README.en.md) |
| Xem phạm vi và kết quả kiểm thử | [Báo cáo kiểm thử](TEST_REPORT.md) |
| Sửa mã hoặc gửi đóng góp | [Hướng dẫn đóng góp](CONTRIBUTING.md) |
| Giới thiệu dự án cho cộng đồng | [Nội dung chia sẻ mẫu](docs/CHIA_SE.md) |
| Tự viết bot khác trên Lumora | [Tài liệu nhà phát triển Lumora](https://getlumora.pages.dev/developers/) |

## Kiểm thử

```bash
# Logic cửa hàng, tích hợp SDK và vòng đời terminal; bỏ qua native runner
.venv/bin/python -m unittest discover -v

# Thêm smoke test với runner thật trên Linux x86_64
.venv/bin/python scripts/install_runner.py
RUN_REAL_RUNNER=1 .venv/bin/python -m unittest discover -v
```

Bộ kiểm thử gồm **65 test**. Smoke test native dùng danh tính tạm và tin đã lưu của chính bot; không cần token thật. Xem [báo cáo](TEST_REPORT.md) để phân biệt kiểm thử cục bộ với một giao dịch thanh toán thực tế.

## Đóng góp và giấy phép

Bạn có thể tùy chỉnh bot cho cửa hàng của mình hoặc gửi pull request. Khi mở issue, mô tả tình huống và kết quả mong đợi; không đính kèm token, mã hàng, thông tin ngân hàng hoặc database thật.

Mã bot trong kho này được phát hành theo **[MIT](LICENSE)**. SDK, ứng dụng và Bot Runner Lumora được phân phối riêng theo giấy phép và điều khoản của từng thành phần; giấy phép của bot không cấp quyền đối với toàn bộ ứng dụng Lumora.

**Khám phá Lumora:** [Trang chủ](https://getlumora.pages.dev/) · [Tải ứng dụng](https://getlumora.pages.dev/download/) · [Tạo bot](https://getlumora.pages.dev/developers/) · [Bản phát hành](https://github.com/hoangtuvungcao/get_lumora/releases)
