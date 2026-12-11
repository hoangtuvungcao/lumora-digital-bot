"""SQLite transactions protect stock, order ownership and payment idempotency."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid


CATEGORIES = {"game": "Game", "ai": "AI", "other": "Dịch vụ số"}
STATES = {
    "awaiting_payment": "Chờ chuyển khoản", "payment_review": "Chờ kiểm tra thanh toán",
    "processing": "Đã thanh toán · đang xử lý", "delivered": "Đã giao hàng",
    "cancelled": "Đã hủy", "expired": "Hết hạn", "refund_pending": "Chờ hoàn tiền",
    "refunded": "Đã hoàn tiền",
}


class ShopError(ValueError):
    pass


def money(value: int) -> str:
    return f"{value:,}".replace(",", ".") + " ₫"


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def number(raw, low=1, high=99):
    try:
        if isinstance(raw, bool) or not re.fullmatch(r"[0-9]{1,12}", str(raw)):
            raise ValueError
        value = int(raw)
    except (ValueError, TypeError):
        raise ShopError("Số lượng hoặc số tiền không hợp lệ.") from None
    if not low <= value <= high:
        raise ShopError(f"Giá trị phải từ {low} đến {high}.")
    return value


class Store:
    def __init__(self, path: str, admins=(), ttl_minutes=30, clock=time.time):
        self.path = str(path)
        self.admins = frozenset(admins)
        self.ttl = ttl_minutes * 60
        self.clock = clock
        Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS products (
                    sku TEXT PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL,
                    price INTEGER NOT NULL CHECK(price>0), mode TEXT NOT NULL,
                    description TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS users (
                    peer TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS cart (
                    peer TEXT NOT NULL, sku TEXT NOT NULL REFERENCES products(sku),
                    qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 99), PRIMARY KEY(peer,sku));
                CREATE TABLE IF NOT EXISTS coupons (
                    code TEXT PRIMARY KEY, percent INTEGER NOT NULL, max_uses INTEGER NOT NULL,
                    expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS quotes (
                    token TEXT PRIMARY KEY, peer TEXT NOT NULL, revision INTEGER NOT NULL,
                    signature TEXT NOT NULL, coupon TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY, peer TEXT NOT NULL, revision INTEGER NOT NULL,
                    state TEXT NOT NULL, subtotal INTEGER NOT NULL, discount INTEGER NOT NULL,
                    total INTEGER NOT NULL, coupon TEXT NOT NULL, created REAL NOT NULL,
                    expires REAL NOT NULL, payment_ref TEXT UNIQUE, delivery TEXT NOT NULL DEFAULT '',
                    UNIQUE(peer,revision));
                CREATE TABLE IF NOT EXISTS order_items (
                    order_id TEXT NOT NULL REFERENCES orders(id), sku TEXT NOT NULL,
                    name TEXT NOT NULL, price INTEGER NOT NULL, qty INTEGER NOT NULL,
                    mode TEXT NOT NULL, PRIMARY KEY(order_id,sku));
                CREATE TABLE IF NOT EXISTS inventory (
                    id INTEGER PRIMARY KEY, sku TEXT NOT NULL REFERENCES products(sku),
                    payload TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
                    reserved TEXT REFERENCES orders(id), sold TEXT REFERENCES orders(id));
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, order_id TEXT NOT NULL, actor TEXT NOT NULL,
                    action TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY, peer TEXT NOT NULL, text TEXT NOT NULL,
                    state TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS outbox (
                    id INTEGER PRIMARY KEY, dedup TEXT UNIQUE NOT NULL, peer TEXT NOT NULL,
                    text TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0,
                    attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS stock_available ON inventory(sku,reserved,sold);
                CREATE INDEX IF NOT EXISTS orders_owner ON orders(peer,created);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(orders)")}
            if "bank" not in columns:
                db.execute("ALTER TABLE orders ADD COLUMN bank TEXT NOT NULL DEFAULT '{}'")

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def require_admin(self, actor):
        if actor not in self.admins:
            raise ShopError("Bạn không có quyền quản trị.")

    def bank(self):
        with self.connection() as db:
            row = db.execute("SELECT value FROM settings WHERE key='bank'").fetchone()
            return json.loads(row["value"]) if row else {}

    def set_bank(self, actor, name, account, holder):
        self.require_admin(actor)
        name, account, holder = name.strip(), account.strip(), holder.strip()
        if (not 2 <= len(name) <= 100 or not 2 <= len(holder) <= 100
                or not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", account)
                or any(ord(c) < 32 for c in name + holder)):
            raise ShopError("Tên ngân hàng/chủ tài khoản dài 2–100 ký tự; tài khoản dài 3–50 ký tự chữ/số hoặc . _ -.")
        bank = {"name": name, "account": account, "holder": holder}
        with self.connection(True) as db:
            db.execute("INSERT INTO settings VALUES('bank',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (dump(bank),))
            self._audit(db, "settings", actor, "bank_updated")

    def _audit(self, db, oid, actor, action):
        db.execute("INSERT INTO audit(order_id,actor,action,created) VALUES(?,?,?,?)",
                   (oid, actor, action, self.clock()))

    def _queue(self, db, dedup, peer, text):
        db.execute("INSERT OR IGNORE INTO outbox(dedup,peer,text) VALUES(?,?,?)", (dedup, peer, text))

    def _notify_admins(self, db, key, text):
        for peer in sorted(self.admins):
            self._queue(db, key + ":" + peer, peer, text)

    def seed(self, demo=False):
        samples = [
            ("steam100", "game", "Steam Wallet 100K", 100000, "auto", "Mã nạp mẫu. Kiểm tra vùng tài khoản trước khi mua."),
            ("gamepass", "game", "PC Game Pass · 1 tháng", 79000, "auto", "Mã kích hoạt mẫu; điều kiện áp dụng theo nhà phát hành."),
            ("ai-consult", "ai", "Tư vấn công cụ AI · 60 phút", 199000, "manual", "Tư vấn chọn công cụ và thiết lập quy trình AI. Hẹn lịch sau thanh toán."),
            ("ai-workflow", "ai", "Thiết lập workflow AI", 399000, "manual", "Cấu hình một workflow theo yêu cầu; thống nhất phạm vi với hỗ trợ trước khi mua."),
            ("design", "other", "Thiết kế banner", 149000, "manual", "Một banner theo nội dung khách cung cấp; bàn giao trong 1–2 ngày làm việc."),
            ("setup", "other", "Cài đặt phần mềm · 1 buổi", 99000, "manual", "Hỗ trợ cài phần mềm có bản quyền; đặt lịch với hỗ trợ."),
        ]
        with self.connection(True) as db:
            db.executemany("INSERT OR IGNORE INTO products VALUES(?,?,?,?,?,?,?)",
                           [(*p, int(demo)) for p in samples])
            if demo:
                for sku in ("steam100", "gamepass"):
                    for i in range(1, 6):
                        key = f"DEMO-{sku.upper()}-{i:03d}-KHONG-CO-GIA-TRI"
                        db.execute("INSERT OR IGNORE INTO inventory(sku,payload,fingerprint) VALUES(?,?,?)",
                                   (sku, key, hashlib.sha256(key.encode()).hexdigest()))

    def upsert_product(self, actor, sku, category, name, price, mode, description):
        self.require_admin(actor)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,23}", sku):
            raise ShopError("SKU cần 2–24 ký tự a-z, 0-9, _ hoặc -.")
        if category not in CATEGORIES or mode not in ("auto", "manual"):
            raise ShopError("Danh mục: game/ai/other. Cách giao: auto/manual.")
        if not 1 <= len(name.strip()) <= 80 or not 1 <= len(description.strip()) <= 600:
            raise ShopError("Tên dài 1–80 ký tự; mô tả dài 1–600 ký tự.")
        price = number(price, 1000, 100000000)
        with self.connection(True) as db:
            old = db.execute("SELECT mode FROM products WHERE sku=?", (sku,)).fetchone()
            if old and old["mode"] != mode:
                pending = db.execute("SELECT 1 FROM inventory WHERE sku=? AND reserved IS NOT NULL AND sold IS NULL", (sku,)).fetchone()
                if pending:
                    raise ShopError("Không thể đổi cách giao khi hàng đang được giữ cho đơn chờ thanh toán.")
            db.execute("""INSERT INTO products VALUES(?,?,?,?,?,?,0)
                ON CONFLICT(sku) DO UPDATE SET category=excluded.category,name=excluded.name,
                price=excluded.price,mode=excluded.mode,description=excluded.description""",
                       (sku, category, name.strip(), price, mode, description.strip()))
            self._audit(db, "catalog", actor, "upsert:" + sku)

    def enable(self, actor, sku, enabled):
        self.require_admin(actor)
        if enabled not in ("0", "1"):
            raise ShopError("Dùng /enable SKU 1 hoặc /enable SKU 0.")
        with self.connection(True) as db:
            if db.execute("UPDATE products SET active=? WHERE sku=?", (int(enabled), sku)).rowcount != 1:
                raise ShopError("Không tìm thấy sản phẩm.")
            self._audit(db, "catalog", actor, "enable:" + sku + ":" + enabled)

    def stock(self, actor, sku, payloads):
        self.require_admin(actor)
        keys = [x.strip() for x in payloads if x.strip()]
        if not 1 <= len(keys) <= 100 or any(len(x) > 600 for x in keys):
            raise ShopError("Nhập 1–100 mã, mỗi dòng một mã (tối đa 600 ký tự/mã).")
        with self.connection(True) as db:
            row = db.execute("SELECT mode FROM products WHERE sku=?", (sku,)).fetchone()
            if not row or row["mode"] != "auto":
                raise ShopError("Chỉ nhập mã cho sản phẩm giao tự động.")
            try:
                db.executemany("INSERT INTO inventory(sku,payload,fingerprint) VALUES(?,?,?)",
                               [(sku, key, hashlib.sha256(key.encode()).hexdigest()) for key in keys])
            except sqlite3.IntegrityError:
                raise ShopError("Có mã trùng. Toàn bộ lần nhập này chưa được lưu.") from None
            self._audit(db, "stock", actor, f"import:{sku}:{len(keys)}")
        return len(keys)

    def coupon(self, actor, code, percent, max_uses, expires):
        self.require_admin(actor)
        code = code.upper().strip()
        if not re.fullmatch(r"[A-Z0-9_-]{3,20}", code) or expires <= self.clock():
            raise ShopError("Mã giảm giá phải có 3–20 ký tự; ngày hết hạn phải ở tương lai.")
        percent, max_uses = number(percent, 1, 90), number(max_uses, 1, 100000)
        with self.connection(True) as db:
            try:
                db.execute("INSERT INTO coupons VALUES(?,?,?,?)", (code, percent, max_uses, expires))
            except sqlite3.IntegrityError:
                raise ShopError("Mã giảm giá đã tồn tại.") from None

    def _expire(self, db):
        rows = db.execute("SELECT id,peer FROM orders WHERE state='awaiting_payment' AND expires<=?", (self.clock(),)).fetchall()
        for o in rows:
            db.execute("UPDATE orders SET state='expired' WHERE id=?", (o["id"],))
            db.execute("UPDATE inventory SET reserved=NULL WHERE reserved=? AND sold IS NULL", (o["id"],))
            self._audit(db, o["id"], "system", "expired")
            self._queue(db, "expired:" + o["id"], o["peer"], f"Đơn {o['id']} đã hết hạn. Không chuyển khoản cho đơn này. Gửi /shop để đặt lại; nếu đã chuyển tiền hãy gửi /support.")
        return len(rows)

    def expire(self):
        with self.connection(True) as db:
            return self._expire(db)

    def products(self, category=None, include_inactive=False):
        self.expire()
        with self.connection() as db:
            rows = db.execute("""SELECT p.*, (SELECT COUNT(*) FROM inventory i WHERE i.sku=p.sku
                AND i.reserved IS NULL AND i.sold IS NULL) stock FROM products p
                WHERE (?=1 OR active=1) AND (? IS NULL OR category=?) ORDER BY category,sku""",
                              (int(include_inactive), category, category)).fetchall()
            return [dict(r) for r in rows]

    def product(self, sku, include_inactive=False):
        for p in self.products(include_inactive=include_inactive):
            if p["sku"] == sku:
                return p
        raise ShopError("Sản phẩm không tồn tại hoặc đã ngừng bán.")

    def change_cart(self, peer, sku, qty=1, remove=False):
        qty = number(qty)
        with self.connection(True) as db:
            self._expire(db)
            db.execute("INSERT OR IGNORE INTO users(peer) VALUES(?)", (peer,))
            p = db.execute("SELECT * FROM products WHERE sku=? AND active=1", (sku,)).fetchone()
            if not remove and not p:
                raise ShopError("Sản phẩm không tồn tại hoặc đã ngừng bán.")
            old = db.execute("SELECT qty FROM cart WHERE peer=? AND sku=?", (peer, sku)).fetchone()
            if remove:
                db.execute("DELETE FROM cart WHERE peer=? AND sku=?", (peer, sku))
            else:
                total = qty + (old["qty"] if old else 0)
                number(total)
                if p["mode"] == "auto":
                    available = db.execute("SELECT COUNT(*) FROM inventory WHERE sku=? AND reserved IS NULL AND sold IS NULL", (sku,)).fetchone()[0]
                    if total > available:
                        raise ShopError(f"Chỉ còn {available} mã khả dụng cho sản phẩm này.")
                if not old and db.execute("SELECT COUNT(*) FROM cart WHERE peer=?", (peer,)).fetchone()[0] >= 8:
                    raise ShopError("Giỏ hàng tối đa 8 sản phẩm khác nhau.")
                db.execute("INSERT INTO cart VALUES(?,?,?) ON CONFLICT(peer,sku) DO UPDATE SET qty=excluded.qty", (peer, sku, total))
            db.execute("UPDATE users SET revision=revision+1 WHERE peer=?", (peer,))

    def clear_cart(self, peer):
        with self.connection(True) as db:
            db.execute("DELETE FROM cart WHERE peer=?", (peer,))
            db.execute("UPDATE users SET revision=revision+1 WHERE peer=?", (peer,))

    def _cart(self, db, peer):
        return [dict(r) for r in db.execute("SELECT p.*,c.qty FROM cart c JOIN products p ON p.sku=c.sku WHERE peer=? ORDER BY sku", (peer,))]

    def _signature(self, items):
        return hashlib.sha256(dump(items).encode()).hexdigest()

    def _discount(self, db, code, subtotal):
        if not code:
            return 0
        c = db.execute("SELECT * FROM coupons WHERE code=?", (code,)).fetchone()
        used = db.execute("SELECT COUNT(*) FROM orders WHERE coupon=? AND state NOT IN ('cancelled','expired','refunded')", (code,)).fetchone()[0]
        if not c or c["expires"] <= self.clock() or used >= c["max_uses"]:
            raise ShopError("Mã giảm giá không hợp lệ, hết hạn hoặc đã hết lượt.")
        return subtotal * c["percent"] // 100

    def quote(self, peer, coupon=""):
        code = coupon.strip().upper()
        with self.connection(True) as db:
            self._expire(db)
            items = self._cart(db, peer)
            if not items:
                return {"items": [], "subtotal": 0, "discount": 0, "total": 0, "token": ""}
            if any(not p["active"] for p in items):
                raise ShopError("Giỏ chứa sản phẩm ngừng bán. Dùng /remove SKU hoặc /clear rồi chọn lại.")
            total = sum(p["price"] * p["qty"] for p in items)
            discount = self._discount(db, code, total)
            revision = db.execute("SELECT revision FROM users WHERE peer=?", (peer,)).fetchone()[0]
            token = uuid.uuid4().hex[:24]
            db.execute("INSERT INTO quotes VALUES(?,?,?,?,?,?)", (token, peer, revision, self._signature(items), code, self.clock()))
            return {"items": items, "subtotal": total, "discount": discount, "total": total-discount, "token": token}

    def checkout(self, peer, token, bank=None):
        with self.connection(True) as db:
            self._expire(db)
            q = db.execute("SELECT * FROM quotes WHERE token=? AND peer=?", (token, peer)).fetchone()
            if not q:
                raise ShopError("Phiên thanh toán không hợp lệ. Gửi /cart để tạo lại.")
            old = db.execute("SELECT * FROM orders WHERE peer=? AND revision=?", (peer, q["revision"])).fetchone()
            if old:
                return dict(old)
            items = self._cart(db, peer)
            revision = db.execute("SELECT revision FROM users WHERE peer=?", (peer,)).fetchone()[0]
            if not items or revision != q["revision"] or self._signature(items) != q["signature"] or self.clock() - q["created"] > 900:
                raise ShopError("Giỏ hàng hoặc giá đã thay đổi / phiên đã hết hạn. Gửi /cart để xác nhận lại.")
            if db.execute("SELECT COUNT(*) FROM orders WHERE peer=? AND state IN ('awaiting_payment','payment_review')", (peer,)).fetchone()[0] >= 3:
                raise ShopError("Bạn đang có 3 đơn chờ. Hãy thanh toán hoặc hủy trước khi đặt thêm.")
            if any(not p["active"] for p in items):
                raise ShopError("Có sản phẩm đã ngừng bán.")
            subtotal = sum(p["price"] * p["qty"] for p in items)
            discount = self._discount(db, q["coupon"], subtotal)
            oid = "LM" + uuid.uuid4().hex[:12].upper()
            db.execute("INSERT INTO orders(id,peer,revision,state,subtotal,discount,total,coupon,created,expires,bank) VALUES(?,?,?,'awaiting_payment',?,?,?,?,?,?,?)",
                       (oid, peer, revision, subtotal, discount, subtotal-discount, q["coupon"], self.clock(), self.clock()+self.ttl, dump(bank or {})))
            for p in items:
                db.execute("INSERT INTO order_items VALUES(?,?,?,?,?,?)", (oid, p["sku"], p["name"], p["price"], p["qty"], p["mode"]))
                if p["mode"] == "auto":
                    keys = db.execute("SELECT id FROM inventory WHERE sku=? AND reserved IS NULL AND sold IS NULL ORDER BY id LIMIT ?", (p["sku"], p["qty"])).fetchall()
                    if len(keys) != p["qty"]:
                        raise ShopError("Hàng vừa hết trong lúc đặt đơn. Giỏ hàng vẫn được giữ; gửi /cart để thử lại.")
                    db.executemany("UPDATE inventory SET reserved=? WHERE id=?", [(oid, r["id"]) for r in keys])
            db.execute("DELETE FROM cart WHERE peer=?", (peer,))
            db.execute("UPDATE users SET revision=revision+1 WHERE peer=?", (peer,))
            self._audit(db, oid, peer, "created")
            self._notify_admins(db, "created:"+oid, f"Đơn mới {oid} · {money(subtotal-discount)}. Chờ khách báo chuyển khoản. /order {oid}")
            return dict(db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())

    def _order(self, db, actor, oid):
        o = db.execute("SELECT * FROM orders WHERE id=?", (oid.upper(),)).fetchone()
        if not o or (o["peer"] != actor and actor not in self.admins):
            raise ShopError("Không tìm thấy đơn hàng của bạn.")
        return dict(o)

    def order(self, actor, oid):
        self.expire()
        with self.connection() as db:
            o = self._order(db, actor, oid)
            o["bank"] = json.loads(o["bank"])
            o["items"] = [dict(r) for r in db.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY sku", (o["id"],))]
            # Keep delivered codes private to the buyer, even in admin order views.
            if actor != o["peer"]:
                o["delivery"] = ""
            return o

    def orders(self, actor, all_orders=False, offset=0):
        if all_orders:
            self.require_admin(actor)
        self.expire()
        with self.connection() as db:
            return [dict(r) for r in db.execute("""SELECT id,state,total,created FROM orders
                WHERE (?=1 OR peer=?) ORDER BY created DESC,id LIMIT 6 OFFSET ?""", (int(all_orders), actor, offset))]

    def claim_payment(self, peer, oid):
        self.expire()
        with self.connection(True) as db:
            o = self._order(db, peer, oid)
            if o["peer"] != peer:
                raise ShopError("Chỉ người mua được báo thanh toán.")
            if o["state"] == "payment_review":
                return
            if o["state"] != "awaiting_payment":
                raise ShopError("Đơn không còn chờ thanh toán. Nếu đã chuyển tiền hãy gửi /support.")
            db.execute("UPDATE orders SET state='payment_review' WHERE id=?", (o["id"],))
            self._audit(db, o["id"], peer, "payment_claimed")
            self._notify_admins(db, "review:"+o["id"], f"Khách báo đã chuyển {money(o['total'])} cho {o['id']}. Kiểm tra sao kê ngân hàng rồi dùng /approve {o['id']} MA_GIAO_DICH. /order {o['id']}")

    def cancel(self, actor, oid):
        self.expire()
        with self.connection(True) as db:
            o = self._order(db, actor, oid)
            if o["state"] == "cancelled":
                return
            allowed = ("awaiting_payment", "payment_review") if actor in self.admins else ("awaiting_payment",)
            if o["state"] not in allowed:
                raise ShopError("Không thể hủy ở trạng thái này. Gửi /support nếu cần xử lý thanh toán / hoàn tiền.")
            db.execute("UPDATE orders SET state='cancelled' WHERE id=?", (o["id"],))
            db.execute("UPDATE inventory SET reserved=NULL WHERE reserved=? AND sold IS NULL", (o["id"],))
            self._audit(db, o["id"], actor, "cancelled")
            self._queue(db, "cancel:"+o["id"], o["peer"], f"Đơn {o['id']} đã hủy. Không chuyển khoản cho đơn này. Nếu đã thanh toán, gửi /support kèm mã đơn.")

    def approve(self, actor, oid, reference):
        self.require_admin(actor)
        reference = reference.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_.:-]{3,80}", reference):
            raise ShopError("Mã giao dịch cần 3–80 ký tự chữ/số hoặc _ . : -.")
        self.expire()
        with self.connection(True) as db:
            o = self._order(db, actor, oid)
            if o["state"] in ("processing", "delivered") and o["payment_ref"] == reference:
                return o["state"]
            if o["state"] != "payment_review":
                raise ShopError("Chỉ duyệt đơn khách đã báo chuyển khoản và đang chờ kiểm tra.")
            items = db.execute("SELECT * FROM order_items WHERE order_id=?", (o["id"],)).fetchall()
            keys = db.execute("SELECT i.payload,p.name FROM inventory i JOIN order_items p ON p.order_id=i.reserved AND p.sku=i.sku WHERE i.reserved=? AND i.sold IS NULL ORDER BY i.id", (o["id"],)).fetchall()
            if len(keys) != sum(p["qty"] for p in items if p["mode"] == "auto"):
                raise ShopError("Kho giữ hàng không khớp. Chưa duyệt thanh toán; cần kiểm tra dữ liệu.")
            state = "processing" if any(p["mode"] == "manual" for p in items) else "delivered"
            delivery = "\n".join(f"{k['name']}: {k['payload']}" for k in keys)
            try:
                db.execute("UPDATE orders SET state=?,payment_ref=?,delivery=? WHERE id=?", (state, reference, delivery, o["id"]))
            except sqlite3.IntegrityError:
                raise ShopError("Mã giao dịch này đã dùng cho một đơn khác.") from None
            db.execute("UPDATE inventory SET sold=? WHERE reserved=?", (o["id"], o["id"]))
            self._audit(db, o["id"], actor, "approved")
            text = f"Đã xác nhận thanh toán {o['id']} · {money(o['total'])}.\nTrạng thái: {STATES[state]}."
            if delivery:
                text += "\n\nMã của bạn:\n" + delivery
            if state == "processing":
                text += "\nDịch vụ cần xử lý sẽ được shop liên hệ / bàn giao tiếp trong cuộc trò chuyện này."
            text += f"\nXem lại bất cứ lúc nào: /order {o['id']}"
            self._queue(db, "approved:"+o["id"], o["peer"], text)
            return state

    def fulfill(self, actor, oid, text):
        self.require_admin(actor)
        text = text.strip()
        if not 1 <= len(text) <= 2000:
            raise ShopError("Nội dung bàn giao cần 1–2.000 ký tự.")
        with self.connection(True) as db:
            o = self._order(db, actor, oid)
            if o["state"] == "delivered":
                return
            if o["state"] != "processing":
                raise ShopError("Chỉ bàn giao dịch vụ đã xác nhận thanh toán.")
            delivery = (o["delivery"] + "\n\nBàn giao dịch vụ:\n" + text).strip()
            db.execute("UPDATE orders SET state='delivered',delivery=? WHERE id=?", (delivery, o["id"]))
            self._audit(db, o["id"], actor, "fulfilled")
            self._queue(db, "fulfilled:"+o["id"], o["peer"], f"Đã bàn giao {o['id']}:\n{delivery}\nCần hỗ trợ: /support {o['id']} nội dung")

    def refund(self, actor, oid, reference=None):
        self.require_admin(actor)
        with self.connection(True) as db:
            o = self._order(db, actor, oid)
            if reference is None:
                if o["state"] == "refund_pending":
                    return
                if o["state"] not in ("processing", "delivered"):
                    raise ShopError("Chỉ xử lý hoàn tiền cho đơn đã thanh toán.")
                state, action = "refund_pending", "refund_requested"
                text = f"Shop đang xử lý hoàn tiền đơn {o['id']}. Tiền chưa được đánh dấu đã hoàn."
            else:
                if not re.fullmatch(r"[A-Za-z0-9_.:-]{3,80}", reference):
                    raise ShopError("Mã giao dịch hoàn tiền không hợp lệ.")
                if o["state"] == "refunded":
                    return
                if o["state"] != "refund_pending":
                    raise ShopError("Đơn phải ở trạng thái chờ hoàn tiền.")
                state, action = "refunded", "refunded:"+reference
                text = f"Shop xác nhận đã hoàn {money(o['total'])} cho đơn {o['id']}. Mã giao dịch hoàn: {reference}."
            db.execute("UPDATE orders SET state=? WHERE id=?", (state, o["id"]))
            # Never put exposed digital keys back into stock after a refund.
            self._audit(db, o["id"], actor, action)
            self._queue(db, state+":"+o["id"], o["peer"], text)

    def ticket(self, peer, text):
        text = text.strip()
        if not 5 <= len(text) <= 1500:
            raise ShopError("Dùng /support nội dung (5–1.500 ký tự), kèm mã đơn nếu có.")
        with self.connection(True) as db:
            if db.execute("SELECT COUNT(*) FROM tickets WHERE peer=? AND state='open'", (peer,)).fetchone()[0] >= 3:
                raise ShopError("Bạn có 3 yêu cầu đang mở. Vui lòng chờ shop phản hồi.")
            tid = "TK"+uuid.uuid4().hex[:10].upper()
            db.execute("INSERT INTO tickets VALUES(?,?,?,'open',?)", (tid, peer, text, self.clock()))
            self._notify_admins(db, tid, f"Hỗ trợ {tid}:\n{text}\nTrả lời: /reply {tid} nội dung")
            return tid

    def reply_ticket(self, actor, tid, text):
        self.require_admin(actor)
        if not 1 <= len(text.strip()) <= 2000:
            raise ShopError("Nội dung phản hồi cần 1–2.000 ký tự.")
        with self.connection(True) as db:
            t = db.execute("SELECT * FROM tickets WHERE id=?", (tid.upper(),)).fetchone()
            if not t or t["state"] != "open":
                raise ShopError("Yêu cầu không tồn tại hoặc đã được trả lời.")
            db.execute("UPDATE tickets SET state='closed' WHERE id=?", (t["id"],))
            self._queue(db, "reply:"+t["id"], t["peer"], f"Phản hồi yêu cầu {t['id']}:\n{text.strip()}")

    def stats(self, actor):
        self.require_admin(actor)
        self.expire()
        with self.connection() as db:
            return {
                "orders": [dict(r) for r in db.execute("SELECT state,COUNT(*) count,SUM(total) total FROM orders GROUP BY state")],
                "outbox": db.execute("SELECT COUNT(*) FROM outbox WHERE sent=0").fetchone()[0],
                "tickets": [dict(r) for r in db.execute("SELECT id,created FROM tickets WHERE state='open' ORDER BY created LIMIT 20")],
                "queue": [dict(r) for r in db.execute("SELECT id,state,total FROM orders WHERE state IN ('payment_review','processing','refund_pending') ORDER BY created LIMIT 20")],
            }

    def pending_messages(self, limit=10):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM outbox WHERE sent=0 AND next_attempt<=? ORDER BY id LIMIT ?", (self.clock(), limit))]

    def mark_message(self, mid, success):
        with self.connection(True) as db:
            db.execute("UPDATE outbox SET sent=?,attempts=attempts+1,next_attempt=? WHERE id=?",
                       (int(success), self.clock()+60, mid))
