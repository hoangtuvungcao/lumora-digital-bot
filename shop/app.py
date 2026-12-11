from collections import deque
from datetime import datetime
from functools import wraps
import logging
import threading
import time

from lumora_bot import Bot

from .config import Config
from .store import CATEGORIES, STATES, ShopError, Store, money, number


LOG = logging.getLogger("lumora_shop")
HOME = [[("Cửa hàng", "shop"), ("Giỏ hàng", "cart")],
        [("Đơn của tôi", "orders:0"), ("Hỗ trợ", "support")],
        [("Hướng dẫn", "help"), ("Điều khoản", "terms")]]

ADMIN_HELP = """Quản trị cửa hàng
/bank — xem ngân hàng; /bank Tên ngân hàng|Số tài khoản|Chủ tài khoản — cấu hình thanh toán
/catalog — tất cả sản phẩm và tồn kho
/product SKU|game/ai/other|Tên|Giá VND|auto/manual|Mô tả
  Tạo mới ở trạng thái ẩn; sửa không làm thay đổi đơn đã đặt.
/enable SKU 1 — mở bán; /enable SKU 0 — ẩn
/stock SKU xuống dòng rồi mỗi dòng một mã giao hàng
/coupon CODE PHAN_TRAM SO_LUOT YYYY-MM-DD — hết hạn cuối ngày, giờ Việt Nam
/allorders — lịch sử mọi đơn
/queue — đơn cần xử lý, yêu cầu hỗ trợ
/approve MA_DON MA_GIAO_DICH — chỉ dùng sau khi kiểm tra tiền thực nhận
/cancel MA_DON — hủy đơn chưa duyệt, trả kho
/fulfill MA_DON nội dung bàn giao — hoàn tất dịch vụ đã thanh toán
/refund MA_DON — ghi nhận đang xử lý hoàn tiền
/refunded MA_DON MA_GIAO_DICH — xác nhận tiền đã hoàn bên ngoài bot
/reply MA_HO_TRO nội dung — phản hồi và đóng yêu cầu
/stats — tổng hợp đơn, doanh thu và thông báo chờ
Bạn cần gửi /start trước để nhận thông báo quản trị.
Bot không tự xác thực chuyển khoản hoặc thực hiện hoàn tiền."""


def chunks(text, size=12000):
    """<=48 KB UTF-8 even with four-byte characters; prefer complete lines."""
    while len(text) > size:
        end = text.rfind("\n", 0, size)
        if end < size // 2:
            end = size
        yield text[:end]
        text = text[end:].lstrip("\n")
    if text:
        yield text


class ShopApp:
    def __init__(self, bot: Bot, store: Store, config: Config, rate_limit=True):
        self.bot, self.store, self.config = bot, store, config
        self.rate_limit = rate_limit
        self._traffic = {}
        self._traffic_lock = threading.Lock()
        self._outbox_lock = threading.Lock()
        self.register()

    def say(self, ctx, text, buttons=None):
        parts = list(chunks(text))
        for i, part in enumerate(parts):
            ctx.reply(part, buttons=buttons if i == len(parts)-1 else None)

    def guard(self, fn):
        @wraps(fn)
        def wrapped(ctx):
            try:
                fn(ctx)
            except ShopError as exc:
                self.say(ctx, str(exc), [[("Giỏ hàng", "cart"), ("Cửa hàng", "shop")]])
            except Exception as exc:
                # Never record customer messages, stock payloads or bank credentials.
                LOG.error("shop_handler_failed type=%s", type(exc).__name__)
                self.say(ctx, "Tạm thời chưa xử lý được. Bạn có thể thử lại; xem /orders trước khi đặt lại đơn hoặc gửi /support.")
            self.flush_outbox()
        return wrapped

    def register(self):
        b = self.bot

        @b.middleware
        def private_only(ctx, next_handler):
            if ctx.is_group:
                ctx.reply("Vui lòng nhắn riêng cho bot và gửi /start để mua hàng.")
                return
            if not ctx.sender or ctx.conv != "d:" + ctx.sender:
                return
            if self.rate_limit:
                now = time.monotonic()
                with self._traffic_lock:
                    if len(self._traffic) > 5000:
                        self._traffic = {p: q for p, q in self._traffic.items() if q and q[-1] > now-60}
                    q = self._traffic.setdefault(ctx.sender, deque())
                    while q and q[0] <= now-60:
                        q.popleft()
                    if len(q) >= 40:
                        if len(q) == 40:
                            q.append(now)
                            ctx.reply("Bạn thao tác quá nhanh. Vui lòng chờ khoảng một phút.")
                        return
                    q.append(now)
            return next_handler()

        commands = {
            "start": ("Mở cửa hàng", self.start), "shop": ("Danh mục dịch vụ", self.shop),
            "cart": ("Giỏ hàng", self.cart), "buy": ("Thêm hàng: /buy SKU số_lượng", self.buy),
            "remove": ("Xóa sản phẩm: /remove SKU", self.remove), "clear": ("Xóa giỏ hàng", self.clear),
            "checkout": ("Xác nhận giỏ: /checkout [mã_giảm_giá]", self.cart),
            "orders": ("Đơn hàng của tôi", self.orders), "order": ("Xem đơn: /order mã_đơn", self.order),
            "paid": ("Báo chuyển khoản: /paid mã_đơn", self.paid),
            "cancel": ("Hủy đơn chưa thanh toán", self.cancel),
            "support": ("Liên hệ: /support nội_dung", self.support),
            "terms": ("Điều khoản mua hàng", self.terms), "help": ("Hướng dẫn", self.help),
            "whoami": ("Xem peer ID của bạn", self.whoami),
        }
        admin_commands = {
            "admin": self.admin, "bank": self.bank, "catalog": self.catalog, "product": self.product_edit,
            "enable": self.enable, "stock": self.stock, "coupon": self.coupon,
            "allorders": self.allorders, "queue": self.queue, "approve": self.approve,
            "fulfill": self.fulfill, "refund": self.refund, "refunded": self.refunded,
            "reply": self.reply_ticket, "stats": self.stats,
        }
        for name, (description, handler) in commands.items():
            b.command(name, description, chats="private")(self.guard(handler))
        for name, handler in admin_commands.items():
            b.command(name, "Quản trị cửa hàng", admin_only=True, chats="private")(self.guard(handler))
        b.on_callback(self.guard(self.callback))
        b.on_new_user(self.guard(self.start))
        b.on_message(self.guard(self.message), kinds=None, chats="private")

        @b.every(15, first_in=15)
        def maintenance():
            try:
                self.store.expire()
                self.flush_outbox()
            except Exception as exc:
                LOG.error("shop_maintenance_failed type=%s", type(exc).__name__)

    def flush_outbox(self):
        if not self._outbox_lock.acquire(blocking=False):
            return
        try:
            for message in self.store.pending_messages():
                try:
                    for part in chunks(message["text"]):
                        self.bot.send("d:" + message["peer"], part)
                except Exception as exc:
                    LOG.warning("notification_retry id=%s type=%s", message["id"], type(exc).__name__)
                    self.store.mark_message(message["id"], False)
                else:
                    self.store.mark_message(message["id"], True)
        finally:
            self._outbox_lock.release()

    def start(self, ctx):
        banner = "CHẾ ĐỘ DEMO — tiền và mã đều là giả lập.\n\n" if self.config.demo else ""
        if not self.bank_details():
            banner += "Shop đang hoàn tất cấu hình thanh toán. Bạn có thể xem sản phẩm và liên hệ hỗ trợ.\n\n"
        self.say(ctx, banner + f"{self.config.name}\n\nGame, công cụ AI và dịch vụ số.\nChọn sản phẩm → kiểm tra giỏ → tạo đơn → chuyển khoản → shop xác nhận và giao hàng.\n\nGửi /help để xem hướng dẫn mua hàng.", HOME)

    def shop(self, ctx, category=None, page=0):
        if category is None:
            self.say(ctx, "Bạn đang tìm dịch vụ nào?", [
                [("Game", "cat:game:0"), ("AI", "cat:ai:0")],
                [("Dịch vụ số khác", "cat:other:0")], [("Giỏ hàng", "cart"), ("Đơn của tôi", "orders:0")]])
            return
        if category not in CATEGORIES:
            raise ShopError("Danh mục không hợp lệ.")
        products = self.store.products(category)
        selected = products[page*4:page*4+4]
        lines = [CATEGORIES[category], ""]
        buttons = []
        for p in selected:
            stock = f"còn {p['stock']} mã" if p["mode"] == "auto" else "xử lý theo lịch hẹn"
            lines.append(f"{p['name']} · {money(p['price'])} · {stock}")
            buttons.append([(p["name"][:48], "product:"+p["sku"])])
        if not selected:
            lines.append("Chưa có sản phẩm đang bán. Gửi /support để shop tư vấn.")
        nav = []
        if page:
            nav.append(("Trang trước", f"cat:{category}:{page-1}"))
        if len(products) > (page+1)*4:
            nav.append(("Trang sau", f"cat:{category}:{page+1}"))
        if nav:
            buttons.append(nav)
        buttons.append([("Danh mục", "shop"), ("Giỏ hàng", "cart")])
        self.say(ctx, "\n".join(lines), buttons)

    def product(self, ctx, sku):
        p = self.store.product(sku)
        mode = f"Giao mã sau khi xác nhận thanh toán · còn {p['stock']} mã." if p["mode"] == "auto" else "Shop xử lý và bàn giao sau thanh toán. Liên hệ hỗ trợ để thống nhất lịch / yêu cầu."
        buttons = []
        if p["mode"] == "manual" or p["stock"]:
            buttons.append([("Thêm vào giỏ", "add:"+sku)])
        buttons.extend([[("Giỏ hàng", "cart"), ("Quay lại", f"cat:{p['category']}:0")]])
        self.say(ctx, f"{p['name']}\n{money(p['price'])}\n\n{p['description']}\n\n{mode}\nMã sản phẩm: {sku}\nMua nhiều: /buy {sku} 2", buttons)

    def buy(self, ctx):
        parts = ctx.args.split()
        if not 1 <= len(parts) <= 2:
            raise ShopError("Dùng /buy SKU [số_lượng].")
        self.store.change_cart(ctx.sender, parts[0], parts[1] if len(parts) > 1 else 1)
        self.cart(ctx, coupon="")

    def cart(self, ctx, coupon=None):
        coupon = (ctx.args.strip() if ctx.command == "checkout" else "") if coupon is None else coupon
        q = self.store.quote(ctx.sender, coupon)
        if not q["items"]:
            self.say(ctx, "Giỏ hàng đang trống. Chọn dịch vụ để bắt đầu.", [[("Xem cửa hàng", "shop")]])
            return
        lines = ["Giỏ hàng", ""]
        for p in q["items"]:
            lines.append(f"{p['qty']} × {p['name']} · {money(p['price'] * p['qty'])}\nXóa: /remove {p['sku']}")
        lines += ["", f"Tạm tính: {money(q['subtotal'])}", f"Giảm giá: {money(q['discount'])}",
                  f"Thanh toán: {money(q['total'])}", "", "Có ưu đãi? Gửi /checkout MA_GIAM_GIA.",
                  f"Khi đặt đơn, bạn đồng ý /terms. Đơn giữ hàng {self.config.ttl_minutes} phút; chuyển đúng số tiền và nội dung ghi trên đơn."]
        self.say(ctx, "\n".join(lines), [[("Đặt đơn · "+money(q["total"]), "checkout:"+q["token"])],
                 [("Mua thêm", "shop"), ("Xóa giỏ", "clear")]])

    def remove(self, ctx):
        if len(ctx.args.split()) != 1:
            raise ShopError("Dùng /remove SKU.")
        self.store.change_cart(ctx.sender, ctx.args.strip(), remove=True)
        self.cart(ctx, coupon="")

    def clear(self, ctx):
        self.store.clear_cart(ctx.sender)
        self.cart(ctx, coupon="")

    def orders(self, ctx, page=0, all_orders=False):
        rows = self.store.orders(ctx.sender, all_orders, page*5)
        lines = ["Đơn hàng toàn shop" if all_orders else "Đơn hàng của bạn", ""]
        buttons = []
        for o in rows[:5]:
            lines.append(f"{o['id']} · {STATES[o['state']]} · {money(o['total'])}")
            buttons.append([(o["id"], "order:"+o["id"])])
        if not rows:
            lines.append("Chưa có đơn hàng.")
        prefix = "allorders" if all_orders else "orders"
        nav = []
        if page:
            nav.append(("Trang trước", f"{prefix}:{page-1}"))
        if len(rows) > 5:
            nav.append(("Trang sau", f"{prefix}:{page+1}"))
        if nav:
            buttons.append(nav)
        buttons.append([("Cửa hàng", "shop")])
        self.say(ctx, "\n".join(lines), buttons)

    def order(self, ctx, oid=None):
        oid = oid or ctx.args.strip()
        if not oid:
            raise ShopError("Dùng /order MA_DON hoặc /orders.")
        o = self.store.order(ctx.sender, oid)
        lines = [f"Đơn {o['id']}", STATES[o["state"]], ""]
        for p in o["items"]:
            lines.append(f"{p['qty']} × {p['name']} · {money(p['price']*p['qty'])}")
        lines += ["", f"Tạm tính: {money(o['subtotal'])}", f"Giảm giá: {money(o['discount'])}", f"Tổng: {money(o['total'])}"]
        buttons = []
        if o["state"] == "awaiting_payment":
            from zoneinfo import ZoneInfo
            expiry = datetime.fromtimestamp(o["expires"], ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%H:%M %d/%m/%Y")
            bank = o["bank"] or self.bank_details()
            lines += ["", f"Ngân hàng: {bank.get('name', '')}", f"Số tài khoản: {bank.get('account', '')}",
                      f"Chủ tài khoản: {bank.get('holder', '')}", f"Số tiền: {money(o['total'])}",
                      f"Nội dung chuyển khoản: {o['id']}", f"Hạn thanh toán: {expiry} (giờ Việt Nam)",
                      "Chỉ bấm Đã chuyển khoản sau khi chuyển tiền thành công. Shop sẽ kiểm tra sao kê."]
            if ctx.sender == o["peer"]:
                buttons.append([("Đã chuyển khoản", "paid:"+o["id"]), ("Hủy đơn", "cancelask:"+o["id"])])
        elif o["state"] == "payment_review":
            lines += ["", "Shop đang kiểm tra tiền thực nhận. Không chuyển khoản thêm lần nữa."]
        if o["delivery"]:
            lines += ["", "Nội dung bàn giao:", o["delivery"]]
        buttons.append([("Đơn hàng", "orders:0"), ("Hỗ trợ", "support")])
        self.say(ctx, "\n".join(lines), buttons)

    def paid(self, ctx, oid=None):
        self.store.claim_payment(ctx.sender, oid or ctx.args.strip())
        self.say(ctx, "Đã gửi yêu cầu kiểm tra thanh toán. Shop sẽ đối chiếu ngân hàng rồi giao hàng; nút này chưa xác nhận tiền đã vào.", [[("Đơn của tôi", "orders:0")]])

    def cancel(self, ctx, oid=None):
        self.store.cancel(ctx.sender, oid or ctx.args.strip())
        self.say(ctx, "Đã hủy đơn. Nếu bạn đã chuyển tiền, hãy gửi /support kèm mã đơn để shop kiểm tra.")

    def support(self, ctx):
        if not ctx.args.strip():
            self.say(ctx, f"{self.config.support}\n\nVí dụ: /support LM... Tôi cần đổi lịch tư vấn.\nKhông gửi mật khẩu hoặc mã OTP.")
            return
        tid = self.store.ticket(ctx.sender, ctx.args)
        self.say(ctx, f"Đã mở yêu cầu {tid}. Shop sẽ phản hồi ngay trong cuộc trò chuyện này.")

    def terms(self, ctx):
        self.say(ctx, "Điều khoản mua hàng\n\nGiá niêm yết bằng VND. Mỗi đơn ghi rõ số tiền, nội dung chuyển khoản và hạn thanh toán.\nHàng tự động: mã được giữ khi đặt đơn và chỉ giao sau khi quản trị viên xác nhận tiền thực nhận. Kiểm tra khu vực và điều kiện sử dụng trước khi mua.\nDịch vụ thủ công: thống nhất phạm vi và thời gian với shop qua /support trước khi thanh toán.\nBạn có thể hủy đơn chưa báo thanh toán. Đơn đã báo chuyển khoản hoặc đã giao cần shop xử lý qua /support; hoàn tiền được thực hiện ngoài bot và có mã giao dịch xác nhận.\nNếu mã lỗi, sai mô tả hoặc chuyển tiền muộn: liên hệ /support kèm mã đơn để kiểm tra / đổi mã / hoàn tiền theo trường hợp.\nBot lưu giỏ hàng, đơn, mã đã mua và yêu cầu hỗ trợ trên máy shop. Chỉ gửi thông tin cần để xử lý đơn. Không gửi mật khẩu, OTP hoặc dữ liệu thanh toán nhạy cảm.", HOME)

    def help(self, ctx):
        self.say(ctx, "Mua hàng trên Lumora\n\n1. /shop → chọn danh mục và sản phẩm; hoặc /buy SKU 2.\n2. /cart để kiểm tra, /remove SKU để xóa, /clear để làm lại.\n3. /checkout MA_GIAM_GIA nếu có ưu đãi, rồi bấm Đặt đơn.\n4. Chuyển đúng số tiền và nội dung ghi trên đơn. Bấm Đã chuyển khoản hoặc /paid MA_DON.\n5. Shop xác nhận tiền thực nhận, bot giao mã hoặc shop bàn giao dịch vụ.\n\n/orders xem lịch sử; /order MA_DON xem lại mã đã giao; /cancel MA_DON hủy đơn chưa báo thanh toán; /support nội_dung để liên hệ.\n/terms điều khoản; /whoami xem peer ID.", HOME)

    def whoami(self, ctx):
        self.say(ctx, "Peer ID của bạn (dùng cho SHOP_ADMINS):\n"+ctx.sender)

    def admin(self, ctx):
        self.store.require_admin(ctx.sender)
        self.say(ctx, ADMIN_HELP)

    def bank_details(self):
        saved = self.store.bank()
        if saved:
            return saved
        if all((self.config.bank_name.strip(), self.config.bank_account.strip(), self.config.bank_holder.strip())):
            return {"name": self.config.bank_name, "account": self.config.bank_account, "holder": self.config.bank_holder}
        return {}

    def bank(self, ctx):
        self.store.require_admin(ctx.sender)
        if ctx.args.strip():
            parts = [p.strip() for p in ctx.args.split("|")]
            if len(parts) != 3:
                raise ShopError("Dùng /bank Tên ngân hàng|Số tài khoản|Chủ tài khoản.")
            self.store.set_bank(ctx.sender, *parts)
        bank = self.bank_details()
        if not bank:
            self.say(ctx, "Chưa có thông tin thanh toán. Dùng /bank Tên ngân hàng|Số tài khoản|Chủ tài khoản. Bot chỉ cho tạo đơn sau khi cấu hình đầy đủ.")
            return
        self.say(ctx, f"Ngân hàng: {bank['name']}\nTài khoản: {bank['account']}\nChủ tài khoản: {bank['holder']}\nThông tin được lưu cho đơn mới; đơn đã đặt giữ nguyên thông tin ngân hàng cũ.")

    def catalog(self, ctx):
        self.store.require_admin(ctx.sender)
        rows = self.store.products(include_inactive=True)
        self.say(ctx, "Danh mục quản trị\n" + "\n".join(
            f"{p['sku']} · {p['name']} · {money(p['price'])} · {p['mode']} · kho {p['stock']} · {'đang bán' if p['active'] else 'ẩn'}" for p in rows))

    def product_edit(self, ctx):
        parts = [p.strip() for p in ctx.args.split("|", 5)]
        if len(parts) != 6:
            raise ShopError("Dùng /product SKU|game/ai/other|Tên|Giá VND|auto/manual|Mô tả")
        self.store.upsert_product(ctx.sender, *parts)
        self.say(ctx, f"Đã lưu {parts[0]}. Sản phẩm mới được ẩn; /enable {parts[0]} 1 để mở bán sau khi kiểm tra giá và kho.")

    def enable(self, ctx):
        parts = ctx.args.split()
        if len(parts) != 2:
            raise ShopError("Dùng /enable SKU 1 hoặc /enable SKU 0.")
        self.store.enable(ctx.sender, *parts)
        self.say(ctx, "Đã cập nhật trạng thái sản phẩm.")

    def stock(self, ctx):
        sku, sep, rest = ctx.args.partition("\n")
        if not sep:
            raise ShopError("Dùng /stock SKU, xuống dòng rồi nhập mỗi dòng một mã giao hàng.")
        n = self.store.stock(ctx.sender, sku.strip(), rest.splitlines())
        self.say(ctx, f"Đã nhập {n} mã vào kho. Không hiển thị lại mã trong phản hồi quản trị.")

    def coupon(self, ctx):
        parts = ctx.args.split()
        if len(parts) != 4:
            raise ShopError("Dùng /coupon CODE PHAN_TRAM SO_LUOT YYYY-MM-DD.")
        from zoneinfo import ZoneInfo
        from datetime import timedelta
        try:
            expiry = (datetime.strptime(parts[3], "%Y-%m-%d").replace(tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")) + timedelta(days=1)).timestamp()
        except ValueError:
            raise ShopError("Ngày hết hạn cần định dạng YYYY-MM-DD.") from None
        self.store.coupon(ctx.sender, parts[0], parts[1], parts[2], expiry)
        self.say(ctx, "Đã tạo mã giảm giá.")

    def allorders(self, ctx):
        self.orders(ctx, all_orders=True)

    def queue(self, ctx):
        stats = self.store.stats(ctx.sender)
        lines = ["Cần xử lý", ""]
        lines += [f"{o['id']} · {STATES[o['state']]} · {money(o['total'])}\n/order {o['id']}" for o in stats["queue"]]
        lines += ["", "Yêu cầu hỗ trợ đang mở:"]+[f"/reply {t['id']} nội dung" for t in stats["tickets"]]
        self.say(ctx, "\n".join(lines))

    def approve(self, ctx):
        parts = ctx.args.split()
        if len(parts) != 2:
            raise ShopError("Sau khi kiểm tra sao kê, dùng /approve MA_DON MA_GIAO_DICH.")
        state = self.store.approve(ctx.sender, *parts)
        self.say(ctx, f"Đã ghi nhận thanh toán. {STATES[state]}. Thông báo đã được đưa vào hàng đợi gửi khách.")

    def fulfill(self, ctx):
        parts = ctx.args.split(maxsplit=1)
        if len(parts) != 2:
            raise ShopError("Dùng /fulfill MA_DON nội_dung_bàn_giao.")
        self.store.fulfill(ctx.sender, *parts)
        self.say(ctx, "Đã ghi nhận bàn giao và đưa thông báo vào hàng đợi.")

    def refund(self, ctx):
        self.store.refund(ctx.sender, ctx.args.strip())
        self.say(ctx, "Đã chuyển sang chờ hoàn tiền. Sau khi thực sự chuyển tiền hoàn, dùng /refunded MA_DON MA_GIAO_DICH.")

    def refunded(self, ctx):
        parts = ctx.args.split()
        if len(parts) != 2:
            raise ShopError("Dùng /refunded MA_DON MA_GIAO_DICH sau khi đã hoàn tiền bên ngoài bot.")
        self.store.refund(ctx.sender, *parts)
        self.say(ctx, "Đã ghi nhận xác nhận hoàn tiền; mã đã giao không được nhập lại kho.")

    def reply_ticket(self, ctx):
        parts = ctx.args.split(maxsplit=1)
        if len(parts) != 2:
            raise ShopError("Dùng /reply MA_HO_TRO nội_dung.")
        self.store.reply_ticket(ctx.sender, *parts)
        self.say(ctx, "Đã trả lời yêu cầu hỗ trợ.")

    def stats(self, ctx):
        stats = self.store.stats(ctx.sender)
        lines = ["Thống kê cửa hàng"]
        revenue = 0
        for o in stats["orders"]:
            lines.append(f"{STATES[o['state']]}: {o['count']} đơn · {money(o['total'])}")
            if o["state"] in ("processing", "delivered"):
                revenue += o["total"]
        lines += [f"Đã thu (không gồm đơn chờ hoàn / đã hoàn): {money(revenue)}",
                  f"Thông báo chưa gửi thành công: {stats['outbox']}"]
        self.say(ctx, "\n".join(lines))

    def message(self, ctx):
        if ctx.command:
            self.say(ctx, "Lệnh chưa đúng. Gửi /help để xem hướng dẫn.", HOME)
        elif ctx.msg_kind != "text":
            self.say(ctx, "Bot chưa nhận đơn qua tệp. Gửi /support kèm mã đơn và mô tả; shop sẽ hướng dẫn bổ sung thông tin.")
        else:
            self.say(ctx, "Chọn danh mục để xem giá; cần tư vấn hãy gửi /support nội_dung.", HOME)

    def callback(self, ctx):
        parts = ctx.data.split(":")
        action = parts[0]
        if action == "shop" and len(parts) == 1:
            self.shop(ctx)
        elif action == "cat" and len(parts) == 3:
            self.shop(ctx, parts[1], number(parts[2], 0, 10000))
        elif action == "product" and len(parts) == 2:
            self.product(ctx, parts[1])
        elif action == "add" and len(parts) == 2:
            self.store.change_cart(ctx.sender, parts[1])
            self.cart(ctx, coupon="")
        elif action == "cart" and len(parts) == 1:
            self.cart(ctx, coupon="")
        elif action == "clear" and len(parts) == 1:
            self.say(ctx, "Xóa toàn bộ giỏ hàng?", [[("Xác nhận xóa", "clearyes"), ("Giữ giỏ", "cart")]])
        elif action == "clearyes" and len(parts) == 1:
            self.clear(ctx)
        elif action == "checkout" and len(parts) == 2:
            bank = self.bank_details()
            if not bank:
                raise ShopError("Shop chưa cấu hình thanh toán nên chưa thể tạo đơn. Vui lòng gửi /support để liên hệ shop.")
            o = self.store.checkout(ctx.sender, parts[1], bank=bank)
            self.order(ctx, o["id"])
        elif action in ("orders", "allorders") and len(parts) == 2:
            self.orders(ctx, number(parts[1], 0, 10000), action == "allorders")
        elif action == "order" and len(parts) == 2:
            self.order(ctx, parts[1])
        elif action == "paid" and len(parts) == 2:
            self.paid(ctx, parts[1])
        elif action == "cancelask" and len(parts) == 2:
            o = self.store.order(ctx.sender, parts[1])
            self.say(ctx, f"Hủy đơn {o['id']}? Chỉ hủy nếu bạn chưa chuyển khoản.", [[("Xác nhận hủy", "cancelyes:"+o["id"]), ("Giữ đơn", "order:"+o["id"])]])
        elif action == "cancelyes" and len(parts) == 2:
            self.cancel(ctx, parts[1])
        elif action == "support" and len(parts) == 1:
            self.support(ctx)
        elif action == "help" and len(parts) == 1:
            self.help(ctx)
        elif action == "terms" and len(parts) == 1:
            self.terms(ctx)
        else:
            raise ShopError("Nút bấm không còn hợp lệ. Gửi /start để mở menu mới.")


def create_app(config: Config, *, local=False, rate_limit=True):
    store = Store(config.data_dir + "/shop.sqlite3", config.admins, config.ttl_minutes)
    store.seed(demo=config.demo)
    bot = Bot(
        name=config.name if local else "", token="" if local else config.token,
        data_dir=config.data_dir + "/lumora", binary=config.binary,
        admins=list(config.admins), allow_groups=False, lang="vi",
        public_directory=not local, lan=not local,
        about="Cửa hàng Game, AI và dịch vụ số. Xem sản phẩm, đặt đơn, theo dõi thanh toán và nhận hàng ngay trong Lumora.",
        help_command=False,
    )
    if local:
        # The SDK falls back to the ambient token even when token="" is supplied.
        bot.token = None
    return ShopApp(bot, store, config, rate_limit=rate_limit)
