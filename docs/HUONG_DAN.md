# Hướng dẫn cài đặt và vận hành Lumora Digital

Bot tiếng Việt dùng **SDK Lumora chính thức 1.1.0**, Bot Runner **1.0.10** và SQLite. Có menu nút bấm, giỏ hàng, mã giảm giá, đơn hàng, chuyển khoản, phân quyền quản trị, kho mã, giao hàng, hỗ trợ và hoàn tiền theo xác nhận của shop.

[Về trang giới thiệu](../README.md) · [Tải Lumora](https://getlumora.pages.dev/download/) · [Tài liệu bot chính thức](https://getlumora.pages.dev/developers/) · [Kết quả kiểm thử](../TEST_REPORT.md)

## Chạy thử ngay

Sau khi cài môi trường Python theo phần bên dưới, chạy từ thư mục gốc dự án:

```bash
.venv/bin/python demo.py
```

Demo không kết nối Lumora, không dùng token, không nhận tiền thật. Nhập `/start`, `/shop` hoặc `/buy steam100 1`; nhập số tương ứng để bấm nút. `:admin` và `:buyer` đổi vai; `:quit` thoát. Dữ liệu nằm trong thư mục tạm và tự xóa khi kết thúc.

Demo đi qua bộ điều phối sự kiện thật của SDK và toàn bộ logic cửa hàng, chỉ thay đường truyền bằng terminal. Mã hàng demo có tiền tố `DEMO-...-KHONG-CO-GIA-TRI`.

## Cài đặt

Cần Python **3.11+** (đã thử trên 3.12), `curl` và Internet. Linux/Windows x86_64 hoặc macOS dùng runner universal.

```bash
git clone https://github.com/hoangtuvungcao/lumora-digital-bot.git
cd lumora-digital-bot
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/install_runner.py
cp .env.example .env
chmod 600 .env
```

Windows dùng `.venv\Scripts\python.exe` thay `.venv/bin/python`; đặt `LUMORAD=.tools/lumora-bot-runner.exe`. Trình cài tải đúng bản từ GitHub được trang Lumora dẫn tới và kiểm tra SHA-256 trước khi cho phép chạy. Không tự ghi đè runner khác checksum.

## Kết nối bot thật

1. Mở Lumora → **Xưởng Bot** → `/newbot`. Đặt tên hiển thị và username kết thúc bằng `bot`, ví dụ `lumora_digital_bot` (nếu còn trống).
2. Điền token vào `LUMORA_BOT_TOKEN` trong `.env`. Nếu cài mới chưa có `.env`, sao chép `.env.example` thành `.env`. Không đưa token lên chat hoặc kho mã.
3. Chạy chế độ lấy peer ID:

   ```bash
   chmod 600 .env
   .venv/bin/python bot.py --bootstrap
   ```

4. Trong Lumora, tìm bot bằng username hoặc mã 9 số in ra ở terminal, nhắn `/whoami`. Chép **peer ID 52 ký tự** vào `SHOP_ADMINS` (nhiều người cách nhau bằng dấu phẩy). Chỉ chủ shop thực hiện bước này trên máy chạy bot; người dùng không tự đăng ký làm quản trị được.
5. Dừng bằng Ctrl+C. Có thể điền `SHOP_BANK_NAME`, `SHOP_BANK_ACCOUNT`, `SHOP_BANK_HOLDER`, tên shop và thông tin hỗ trợ trong `.env`; hoặc cấu hình ngân hàng bằng `/bank` sau khi chạy với quyền admin.
6. Kiểm tra và chạy:

   ```bash
   .venv/bin/python bot.py --check
   .venv/bin/python bot.py
   ```

`--check` kiểm tra token có đúng dạng, admin và runner; chưa xác thực token với mạng Lumora hay tài khoản ngân hàng. Bot được phép khởi động khi chưa có ngân hàng để chủ shop cấu hình, nhưng **chặn tạo đơn** đến khi có đủ thông tin thanh toán. Chế độ `--bootstrap` chặn mua hàng, chỉ phục vụ khởi tạo. Mọi quản trị viên phải nhắn `/start` cho bot trước để nhận thông báo; bot Lumora không được chủ động bắt đầu cuộc trò chuyện.

Mỗi token chỉ chạy một tiến trình trên một máy. Token và dữ liệu không nằm trong mã nguồn. Bot đọc `.env` theo dạng literal `KEY=value`, không thực thi lệnh shell và không ghi đè biến môi trường đã được hệ thống đặt.

## Thêm sản phẩm và mở bán

Lần chạy thật đầu tiên tạo 6 sản phẩm mẫu **đang ẩn**, không có mã hàng demo. Chủ shop cần sửa tên, giá, mô tả, cung cấp hàng thật rồi mở bán. Các mẫu Game, AI và dịch vụ khác chỉ để bắt đầu cấu hình.

Nhắn riêng cho bot bằng tài khoản đã khai báo trong `SHOP_ADMINS`:

```text
/admin
/bank Tên ngân hàng|Số tài khoản thật|Chủ tài khoản
/catalog
/product steam100|game|Steam Wallet 100K|100000|auto|Mã nạp đúng khu vực đã thống nhất với khách.
```

Nhập kho bằng **một tin nhắn nhiều dòng**:

```text
/stock steam100
MA-HANG-THAT-001
MA-HANG-THAT-002
```

Sau khi kiểm tra:

```text
/enable steam100 1
/product ai-consult|ai|Tư vấn AI 60 phút|199000|manual|Hẹn lịch trước khi thanh toán; bàn giao một buổi tư vấn.
/enable ai-consult 1
/product design|other|Thiết kế banner|149000|manual|Một banner, thống nhất yêu cầu qua hỗ trợ, bàn giao 1–2 ngày làm việc.
/enable design 1
/coupon XINCHAO 10 50 2027-12-31
```

`/bank` không kèm tham số hiển thị cấu hình hiện tại. Chỉ quản trị viên được sửa; cấu hình lưu trong SQLite và ưu tiên hơn biến `SHOP_BANK_*`. Đơn đã tạo lưu bản chụp ngân hàng của thời điểm đặt, nên việc đổi tài khoản nhận tiền không sửa hướng dẫn trên đơn cũ.

Danh mục: `game`, `ai`, `other`. `auto` giao mã từ kho; `manual` shop tự xử lý và bàn giao bằng `/fulfill`. SKU dài 2–24 ký tự, tên tối đa 80 ký tự, giá nguyên từ 1.000 đến 100.000.000 VND. Mã giảm giá giảm 1–90%, hết hạn cuối ngày chỉ định theo giờ Việt Nam. `/enable SKU 0` ẩn sản phẩm; sửa sản phẩm bằng `/product` giữ nguyên trạng thái đang bán/ẩn.

Kho kiểm tra mã trùng toàn bộ sản phẩm, kể cả mã đã bán. Một lần nhập có mã trùng sẽ bị hủy toàn bộ. Mỗi đơn giữ riêng snapshot tên/giá/cách giao; thay đổi catalog không làm thay đổi đơn cũ.

## Luồng mua hàng và thanh toán

Khách dùng `/shop` → chọn hàng → `/cart` → bấm **Đặt đơn**. Nếu có ưu đãi, dùng `/checkout MA_GIAM_GIA` trước khi đặt. `/buy SKU 2` thêm số lượng; `/remove SKU` hoặc `/clear` sửa giỏ.

Đơn ghi ngân hàng, số tài khoản, số tiền, nội dung chuyển khoản riêng và giờ hết hạn. Hàng tự động được giữ bằng giao dịch SQLite ngay khi đặt. Mặc định giữ 30 phút, có thể cấu hình `SHOP_ORDER_TTL_MINUTES` từ 5 đến 1440.

| Trạng thái | Ý nghĩa / thao tác |
| --- | --- |
| Chờ chuyển khoản | Khách chuyển tiền rồi bấm **Đã chuyển khoản** hoặc `/paid MA_DON`. Có thể `/cancel MA_DON` nếu chưa trả tiền. |
| Chờ kiểm tra thanh toán | Chưa xác nhận tiền vào. Shop kiểm tra sao kê, đúng số tiền/nội dung rồi `/approve MA_DON MA_GIAO_DICH`. |
| Đang xử lý | Đã thu tiền, còn dịch vụ thủ công. Dùng `/fulfill MA_DON nội dung bàn giao` để hoàn tất **tất cả phần dịch vụ** của đơn. |
| Đã giao | Mã tự động đã cấp hoặc dịch vụ đã bàn giao. Khách xem lại bằng `/order MA_DON`. |
| Hết hạn / đã hủy | Mã chưa giao được trả lại kho. Nếu khách đã chuyển tiền, phải liên hệ `/support` để shop đối chiếu. |
| Chờ hoàn tiền | `/refund MA_DON` ghi nhận yêu cầu xử lý, chưa thực hiện chuyển tiền. |
| Đã hoàn tiền | Shop đã hoàn tiền bên ngoài bot, xác nhận bằng `/refunded MA_DON MA_GIAO_DICH_HOAN`. Mã từng giao không được đưa lại kho. |

Bot **chưa tích hợp ngân hàng/webhook đối soát** và không tự chuyển tiền hoàn. Bấm “Đã chuyển khoản” chỉ là lời báo của khách. Mã giao dịch khi `/approve` phải lấy từ ngân hàng; một mã không dùng cho hai đơn. Đơn đã báo thanh toán không tự hết hạn để tránh trả kho khi đang đối chiếu; shop xử lý ở `/queue`, hủy bằng `/cancel` chỉ sau khi đã kiểm tra chưa nhận tiền.

Đặt đơn lặp từ cùng một giỏ không tạo đơn mới. Thay giỏ, thay giá hoặc dùng phiên xác nhận quá 15 phút sẽ yêu cầu xem giỏ lại. Mỗi khách tối đa 3 đơn chờ, giỏ tối đa 8 SKU và 99 đơn vị/SKU. Giá giảm dùng số nguyên VND. Các nút trong nhóm không thể xem hay mua hàng; giao dịch chỉ trong tin riêng.

## Hỗ trợ và quản trị

```text
/orders                           # đơn của khách
/order LM...                      # chi tiết và mã đã giao của chính khách
/support LM... Tôi cần hỗ trợ      # mở yêu cầu hỗ trợ

/allorders                        # mọi đơn, dành cho quản trị
/queue                            # đơn và yêu cầu cần xử lý
/approve LM... BANK-TXN-001        # sau khi thực sự đối soát
/fulfill LM... Đã bàn giao ...
/reply TK... Nội dung phản hồi
/stats
```

Quản trị viên thấy trạng thái và tổng tiền của mọi đơn; mã bàn giao chỉ xuất hiện trong chi tiết đơn của người mua. Dữ liệu kho vẫn do chủ máy kiểm soát. Lịch sử thay đổi trạng thái được lưu trong bảng `audit`, không ghi mã hàng vào log ứng dụng.

Thông báo đơn/giao hàng/hỗ trợ lưu trong outbox cùng giao dịch dữ liệu. Lỗi gửi sẽ thử lại sau ít nhất 60 giây; vòng bảo trì chạy mỗi 15 giây. Trường hợp tiến trình dừng ngay sau khi gửi nhưng trước khi ghi nhận, thông báo có thể được gửi lại. Việc cấp mã và duyệt thanh toán không lặp. `/order` luôn cho khách tra cứu phần đã bàn giao.

## Kiểm thử

```bash
# Tất cả kiểm thử, bao gồm Bot Runner native thật (Linux x86_64)
RUN_REAL_RUNNER=1 .venv/bin/python -m unittest discover -v

# Chỉ logic + tích hợp SDK, không khởi động runner
.venv/bin/python -m unittest discover -v

# Kiểm tra checksum runner đang có
.venv/bin/python scripts/install_runner.py --check
```

Bộ kiểm thử dùng database/thư mục tạm riêng. Smoke test native tắt public directory, LAN, Nostr, DHT và UPnP, chỉ gửi vào **tin đã lưu của chính bot**, không nhắn người khác. Test tích hợp kiểm tra luồng mua/giao hàng qua dispatcher và serializer của SDK; transport được giả lập để không cần token hoặc khách thật.

Trước khi mở bán trên tài khoản thật, dùng một sản phẩm giá thử do bạn chủ động cấu hình: nhắn `/start`, đặt đơn từ tài khoản khách, chuyển tiền, đối soát và duyệt từ tài khoản quản trị, xem lại mã, rồi thử hủy đơn chưa thanh toán và liên hệ hỗ trợ. Đây là bước còn phụ thuộc vào tài khoản/mạng/ngân hàng của bạn.

## Chạy bằng terminal, đóng VS Code là dừng

Bot chạy bằng terminal, **không cài systemd/systemctl, không dùng nohup/disown và không tự chạy khi mở máy**. Để gắn vòng đời bot với VS Code / Antigravity trên Linux, chạy trong terminal tích hợp:

```bash
.venv/bin/python run_terminal.py --bootstrap   # lấy /whoami, chưa mở bán
# Dừng phiên cấu hình bằng Ctrl+C trước khi chạy phiên bán hàng:
.venv/bin/python run_terminal.py
```

Launcher gắn với tiến trình IDE cha và kiểm tra mỗi giây. Khi IDE kết thúc, launcher gửi SIGTERM để bot lưu dữ liệu và tắt runner; Ctrl+C hoặc đóng terminal cũng dừng. Ẩn bảng Terminal vẫn cho bot chạy. Chỉ chạy một phiên.

Đã có VS Code Tasks trong [.vscode/tasks.json](../.vscode/tasks.json): mở **Terminal → Run Task → Lumora: lấy ID admin** hoặc **Lumora: chạy bot trong terminal**. Task bán hàng không tự bật bảng terminal khi chạy bình thường; mở Terminal để xem log hoặc dừng. Không có tác vụ tự khởi động cùng workspace.

Launcher theo dõi IDE hiện hỗ trợ Linux. Trên Windows/macOS, chạy `bot.py` trong terminal tích hợp và dừng bằng Ctrl+C; chưa kiểm thử tự dừng theo vòng đời IDE trên các hệ điều hành đó.

## Sao lưu

Toàn bộ dữ liệu thật ở `SHOP_DATA_DIR` (mặc định `data/`): `shop.sqlite3` cùng các file SQLite WAL/SHM nếu đang chạy, và `lumora/` chứa danh tính, lịch sử, log của runner. **Dừng bot rồi sao lưu cả thư mục `data/` và `.env`** vào nơi riêng tư. Không chỉ chép file SQLite trong lúc bot đang chạy. Không dùng dữ liệu demo thay dữ liệu thật.

Nếu thu hồi token trong Xưởng Bot: dừng bot, sao lưu, chuyển riêng `data/lumora/` sang thư mục lưu trữ khác, rồi điền token mới và chạy lại. Giữ `data/shop.sqlite3` và `SHOP_DATA_DIR` để bảo toàn đơn/kho; runner sẽ tạo lại thư mục danh tính. Không chạy hai bản cùng token. Lỗi runner xem `data/lumora/runner.log`; không gửi toàn bộ log/backup chứa thông tin riêng tư lên kênh công khai.

Tài liệu đã đối chiếu: [Bắt đầu nhanh](https://getlumora.pages.dev/developers/quickstart/), [SDK Python](https://getlumora.pages.dev/developers/reference/python/), [JSON API](https://getlumora.pages.dev/developers/api/), [Vận hành](https://getlumora.pages.dev/developers/production/) và [release metadata](https://getlumora.pages.dev/releases.json).
