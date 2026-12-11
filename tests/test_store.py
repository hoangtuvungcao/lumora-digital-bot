from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest

from shop.store import ShopError, Store, money, number


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = 1800000000.0
        self.path = str(Path(self.temp.name) / "shop.db")
        self.s = Store(self.path, ("admin",), clock=lambda: self.now)
        self.s.seed(True)

    def order(self, user="alice", sku="steam100", qty=1, coupon=""):
        self.s.change_cart(user, sku, qty)
        return self.s.checkout(user, self.s.quote(user, coupon)["token"])

    def paid_order(self, user="alice", sku="steam100", ref="BANK001"):
        o = self.order(user, sku)
        self.s.claim_payment(user, o["id"])
        self.s.approve("admin", o["id"], ref)
        return self.s.order(user, o["id"])

    def count(self, table, where="1", params=()):
        with self.s.connection() as db:
            return db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]

    def test_production_seed_is_hidden_and_has_no_fake_stock(self):
        fresh = Store(str(Path(self.temp.name)/"production.db"))
        fresh.seed()
        self.assertEqual([], fresh.products())
        self.assertEqual(6, len(fresh.products(include_inactive=True)))
        self.assertTrue(all(p["stock"] == 0 for p in fresh.products(include_inactive=True)))

    def test_seed_never_overwrites_admin_product(self):
        self.s.upsert_product("admin", "steam100", "game", "Giá thật", 120000, "auto", "Mô tả thật")
        self.s.seed(True)
        self.assertEqual(120000, self.s.product("steam100")["price"])
        self.assertEqual(5, self.s.product("steam100")["stock"])

    def test_catalog_management_and_validation(self):
        self.s.upsert_product("admin", "new-ai", "ai", "Tư vấn mới", "50000", "manual", "Một buổi")
        with self.assertRaises(ShopError):
            self.s.product("new-ai")
        self.s.enable("admin", "new-ai", "1")
        self.assertEqual("Tư vấn mới", self.s.product("new-ai")["name"])
        for args in [('../bad','game','Name',1000,'manual','desc'), ('ok','bad','Name',1000,'manual','desc'), ('ok','game','Name',1000,'bad','desc'), ('ok','game','',1000,'auto','desc')]:
            with self.subTest(args=args), self.assertRaises(ShopError):
                self.s.upsert_product("admin", *args)
        with self.assertRaises(ShopError):
            self.s.enable("admin", "new-ai", "yes")

    def test_bank_configuration_is_admin_only_validated_and_persistent(self):
        with self.assertRaises(ShopError):self.s.set_bank('alice','Bank','123456','Owner')
        with self.assertRaises(ShopError):self.s.set_bank('admin','Bank','bad account','Owner')
        with self.assertRaises(ShopError):self.s.set_bank('admin','Bank\nInjected','123456','Owner')
        self.s.set_bank('admin','Bank','123456','Owner')
        restarted=Store(self.path,('admin',))
        self.assertEqual({'name':'Bank','account':'123456','holder':'Owner'},restarted.bank())

    def test_bank_schema_upgrade_preserves_existing_orders(self):
        o=self.order()
        with self.s.connection(True) as db:
            db.execute('ALTER TABLE orders DROP COLUMN bank')
        restarted=Store(self.path,('admin',),clock=lambda:self.now)
        result=restarted.order('alice',o['id'])
        self.assertEqual(o['total'],result['total'])
        self.assertEqual({},result['bank'])

    def test_store_admin_permissions_are_independent_of_sdk(self):
        methods = [lambda:self.s.stock('alice','steam100',['KEY']),
                   lambda:self.s.enable('alice','steam100','0'),
                   lambda:self.s.upsert_product('alice','xx','game','Test',1000,'auto','Desc'),
                   lambda:self.s.coupon('alice','TEST',10,1,self.now+100),
                   lambda:self.s.stats('alice'),lambda:self.s.orders('alice',True),
                   lambda:self.s.approve('alice','MISSING','BANK'),
                   lambda:self.s.fulfill('alice','MISSING','Delivery'),
                   lambda:self.s.refund('alice','MISSING'),
                   lambda:self.s.reply_ticket('alice','MISSING','Response')]
        for fn in methods:
            with self.subTest(fn=fn), self.assertRaises(ShopError):
                fn()

    def test_stock_import_is_atomic_and_rejects_duplicate_codes(self):
        self.assertEqual(2, self.s.stock('admin','steam100',['REAL-1','REAL-2']))
        with self.assertRaises(ShopError):
            self.s.stock('admin','steam100',['REAL-3','REAL-1'])
        self.assertEqual(7, self.s.product('steam100')['stock'])
        with self.assertRaises(ShopError):
            self.s.stock('admin','gamepass',['REAL-1'])
        with self.assertRaises(ShopError):
            self.s.stock('admin','ai-consult',['CODE'])

    def test_input_numbers_are_bounded_integers(self):
        for value in ['-1','0','100','1.5','1e2','nan',True,None,'9'*1000]:
            with self.subTest(value=value), self.assertRaises(ShopError):
                number(value)
        self.assertEqual(99, number('99'))
        self.assertEqual('100.000 ₫', money(100000))

    def test_cart_accumulates_removes_and_clears(self):
        self.s.change_cart('alice','steam100',2)
        self.s.change_cart('alice','steam100',1)
        self.assertEqual(3,self.s.quote('alice')['items'][0]['qty'])
        self.s.change_cart('alice','steam100',remove=True)
        self.assertEqual([],self.s.quote('alice')['items'])
        self.s.change_cart('alice','ai-consult',1)
        self.s.clear_cart('alice')
        self.assertEqual([],self.s.quote('alice')['items'])

    def test_cart_limits_and_unavailable_skus(self):
        with self.assertRaises(ShopError):self.s.change_cart('alice','steam100',6)
        with self.assertRaises(ShopError):self.s.change_cart('alice','missing')
        for i in range(9):
            sku=f'prod{i}'
            self.s.upsert_product('admin',sku,'other',sku,1000,'manual','Description')
            self.s.enable('admin',sku,'1')
            if i<8:self.s.change_cart('alice',sku)
            else:
                with self.assertRaises(ShopError):self.s.change_cart('alice',sku)

    def test_checkout_reserves_exact_stock_and_clears_cart(self):
        o=self.order(qty=2)
        self.assertEqual(200000,o['total'])
        self.assertEqual(3,self.s.product('steam100')['stock'])
        self.assertEqual([],self.s.quote('alice')['items'])
        self.assertEqual(2,self.count('inventory','reserved=?',(o['id'],)))
        self.assertEqual(0,self.count('inventory','sold IS NOT NULL'))

    def test_repeated_or_parallel_checkout_cannot_duplicate_order(self):
        self.s.change_cart('alice','steam100')
        q1,q2=self.s.quote('alice'),self.s.quote('alice')
        tokens=[q1['token'],q2['token']]*4
        with ThreadPoolExecutor(max_workers=8) as pool:
            orders=list(pool.map(lambda t:self.s.checkout('alice',t),tokens))
        self.assertEqual(1,len({o['id'] for o in orders}))
        self.assertEqual(1,self.count('orders'))
        self.assertEqual(4,self.s.product('steam100')['stock'])

    def test_cannot_checkout_another_buyers_quote(self):
        self.s.change_cart('alice','steam100')
        token=self.s.quote('alice')['token']
        with self.assertRaises(ShopError):self.s.checkout('bob',token)
        self.assertEqual(0,self.count('orders'))

    def test_stale_cart_price_and_expired_quotes_require_reconfirmation(self):
        self.s.change_cart('alice','steam100')
        old=self.s.quote('alice')['token']
        self.s.change_cart('alice','steam100')
        with self.assertRaises(ShopError):self.s.checkout('alice',old)
        old=self.s.quote('alice')['token']
        self.s.upsert_product('admin','steam100','game','Steam',110000,'auto','Description')
        with self.assertRaises(ShopError):self.s.checkout('alice',old)
        old=self.s.quote('alice')['token']
        self.now+=901
        with self.assertRaises(ShopError):self.s.checkout('alice',old)
        self.assertEqual(0,self.count('orders'))

    def test_deactivated_product_cannot_be_purchased(self):
        self.s.change_cart('alice','steam100')
        q=self.s.quote('alice')
        self.s.enable('admin','steam100','0')
        with self.assertRaises(ShopError):self.s.quote('alice')
        with self.assertRaises(ShopError):self.s.checkout('alice',q['token'])
        self.s.change_cart('alice','steam100',remove=True)
        self.assertEqual([],self.s.quote('alice')['items'])

    def test_last_item_competition_has_one_winner(self):
        self.s.upsert_product('admin','last','game','Last key',1000,'auto','One key')
        self.s.stock('admin','last',['ONE-LAST-KEY'])
        self.s.enable('admin','last','1')
        for p in ('alice','bob'):self.s.change_cart(p,'last')
        tokens={p:self.s.quote(p)['token'] for p in ('alice','bob')}
        barrier=threading.Barrier(2)
        def buy(p):
            separate=Store(self.path,('admin',),clock=lambda:self.now)
            barrier.wait()
            try:return separate.checkout(p,tokens[p])['id']
            except ShopError:return None
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(buy,('alice','bob')))
        self.assertEqual(1,sum(x is not None for x in results))
        self.assertEqual(1,self.count('orders'))
        self.assertEqual(1,self.count('cart'))  # loser's cart survives rollback

    def test_partial_checkout_failure_rolls_back_everything(self):
        for p in ('alice','bob'):self.s.change_cart(p,'steam100',5)
        self.s.change_cart('bob','ai-consult')
        q=self.s.quote('bob')
        self.s.checkout('alice',self.s.quote('alice')['token'])
        with self.assertRaises(ShopError):self.s.checkout('bob',q['token'])
        self.assertEqual(1,self.count('orders'))
        self.assertEqual(1,self.count('order_items'))
        self.assertEqual(2,len(self.s.quote('bob')['items']))

    def test_expiry_returns_stock_and_cannot_be_paid(self):
        o=self.order()
        self.now+=1801
        self.assertEqual(1,self.s.expire())
        self.assertEqual('expired',self.s.order('alice',o['id'])['state'])
        self.assertEqual(5,self.s.product('steam100')['stock'])
        with self.assertRaises(ShopError):self.s.claim_payment('alice',o['id'])
        self.assertEqual(0,self.s.expire())

    def test_claimed_payment_does_not_expire_or_deliver_itself(self):
        o=self.order()
        self.s.claim_payment('alice',o['id'])
        self.s.claim_payment('alice',o['id'])
        self.now+=86400
        self.s.expire()
        self.assertEqual('payment_review',self.s.order('alice',o['id'])['state'])
        self.assertEqual(4,self.s.product('steam100')['stock'])
        self.assertEqual('',self.s.order('alice',o['id'])['delivery'])
        self.assertEqual(1,self.count('audit',"action='payment_claimed'"))

    def test_order_ownership_blocks_reads_cancel_and_payment_claims(self):
        o=self.order()
        for fn in [lambda:self.s.order('bob',o['id']),lambda:self.s.cancel('bob',o['id']),lambda:self.s.claim_payment('bob',o['id']),lambda:self.s.claim_payment('admin',o['id'])]:
            with self.assertRaises(ShopError):fn()
        self.assertEqual([],self.s.orders('bob'))

    def test_cancellation_returns_stock_and_review_requires_admin(self):
        o=self.order()
        self.s.cancel('alice',o['id'])
        self.s.cancel('alice',o['id'])
        self.assertEqual(5,self.s.product('steam100')['stock'])
        o=self.order()
        self.s.claim_payment('alice',o['id'])
        with self.assertRaises(ShopError):self.s.cancel('alice',o['id'])
        self.s.cancel('admin',o['id'])
        self.assertEqual('cancelled',self.s.order('alice',o['id'])['state'])
        self.assertEqual(5,self.s.product('steam100')['stock'])

    def test_automatic_delivery_is_idempotent_and_private(self):
        o=self.paid_order()
        self.assertEqual('delivered',o['state'])
        self.assertIn('DEMO-STEAM100-001',o['delivery'])
        self.s.approve('admin',o['id'],'BANK001')
        self.assertEqual(1,self.count('inventory','sold=?',(o['id'],)))
        self.assertEqual('',self.s.order('admin',o['id'])['delivery'])
        self.assertEqual(1,self.count('outbox','dedup=?',('approved:'+o['id'],)))
        with self.assertRaises(ShopError):self.s.cancel('admin',o['id'])

    def test_no_approve_before_claim_and_no_reused_bank_reference(self):
        a=self.order()
        with self.assertRaises(ShopError):self.s.approve('admin',a['id'],'BANK001')
        self.s.claim_payment('alice',a['id'])
        self.s.approve('admin',a['id'],'BANK001')
        b=self.order('bob')
        self.s.claim_payment('bob',b['id'])
        with self.assertRaises(ShopError):self.s.approve('admin',b['id'],'bank001')
        self.assertEqual('payment_review',self.s.order('bob',b['id'])['state'])
        with self.assertRaises(ShopError):self.s.approve('admin',b['id'],'x')

    def test_corrupted_reservation_cannot_be_approved(self):
        o=self.order()
        self.s.claim_payment('alice',o['id'])
        with self.s.connection(True) as db:db.execute('UPDATE inventory SET reserved=NULL WHERE reserved=?',(o['id'],))
        with self.assertRaises(ShopError):self.s.approve('admin',o['id'],'BANK001')
        self.assertEqual('payment_review',self.s.order('alice',o['id'])['state'])

    def test_mixed_order_manual_fulfillment_preserves_automatic_keys(self):
        self.s.change_cart('alice','ai-consult')
        o=self.paid_order()
        self.assertEqual('processing',o['state'])
        self.assertIn('DEMO-',o['delivery'])
        self.s.fulfill('admin',o['id'],'Đã hẹn lịch tư vấn ngày mai')
        result=self.s.order('alice',o['id'])
        self.assertEqual('delivered',result['state'])
        self.assertIn('DEMO-',result['delivery'])
        self.assertIn('ngày mai',result['delivery'])
        self.s.fulfill('admin',o['id'],'Nội dung lặp không được ghi đè')
        self.assertEqual(result['delivery'],self.s.order('alice',o['id'])['delivery'])

    def test_manual_order_cannot_be_fulfilled_before_payment(self):
        o=self.order(sku='ai-consult')
        with self.assertRaises(ShopError):self.s.fulfill('admin',o['id'],'Delivery')

    def test_price_and_fulfillment_mode_snapshots_survive_catalog_changes(self):
        o=self.order(sku='ai-consult')
        self.s.upsert_product('admin','ai-consult','ai','Changed',1000,'auto','New mode')
        self.s.claim_payment('alice',o['id'])
        self.assertEqual('processing',self.s.approve('admin',o['id'],'BANK001'))
        snap=self.s.order('alice',o['id'])
        self.assertEqual(199000,snap['total'])
        self.assertEqual('manual',snap['items'][0]['mode'])

    def test_reserved_automatic_product_cannot_change_mode(self):
        self.order()
        with self.assertRaises(ShopError):
            self.s.upsert_product('admin','steam100','game','Changed',1000,'manual','Changed')

    def test_refunds_require_paid_order_and_never_resell_exposed_keys(self):
        unpaid=self.order('bob')
        with self.assertRaises(ShopError):self.s.refund('admin',unpaid['id'])
        paid=self.paid_order()
        with self.assertRaises(ShopError):self.s.refund('admin',paid['id'],'REFUND001')
        self.s.refund('admin',paid['id'])
        self.s.refund('admin',paid['id'])
        self.assertEqual('refund_pending',self.s.order('alice',paid['id'])['state'])
        self.s.refund('admin',paid['id'],'REFUND001')
        self.s.refund('admin',paid['id'],'REFUND001')
        self.assertEqual('refunded',self.s.order('alice',paid['id'])['state'])
        self.assertEqual(1,self.count('inventory','sold=?',(paid['id'],)))

    def test_coupon_math_is_integer_and_exhaustion_is_transactional(self):
        self.s.coupon('admin','HELLO',15,1,self.now+1000)
        a=self.order(coupon='hello')
        self.assertEqual(15000,a['discount'])
        self.assertEqual(85000,a['total'])
        self.s.change_cart('bob','steam100')
        with self.assertRaises(ShopError):self.s.quote('bob','HELLO')
        self.s.cancel('alice',a['id'])
        b=self.s.checkout('bob',self.s.quote('bob','HELLO')['token'])
        self.assertEqual(85000,b['total'])

    def test_coupon_last_use_race_and_expiry(self):
        self.s.coupon('admin','LAST',10,1,self.now+100)
        tokens={}
        for p in ('alice','bob'):
            self.s.change_cart(p,'ai-consult')
            tokens[p]=self.s.quote(p,'LAST')['token']
        self.s.checkout('alice',tokens['alice'])
        with self.assertRaises(ShopError):self.s.checkout('bob',tokens['bob'])
        self.now+=101
        with self.assertRaises(ShopError):self.s.quote('bob','LAST')
        with self.assertRaises(ShopError):self.s.coupon('admin','LAST',10,1,self.now+100)
        with self.assertRaises(ShopError):self.s.coupon('admin','x',10,1,self.now+100)

    def test_pending_order_limit_does_not_discard_cart(self):
        for _ in range(3):self.order(sku='ai-consult')
        self.s.change_cart('alice','ai-consult')
        with self.assertRaises(ShopError):self.s.checkout('alice',self.s.quote('alice')['token'])
        self.assertEqual(3,self.count('orders'))
        self.assertEqual(1,len(self.s.quote('alice')['items']))

    def test_support_ticket_lifecycle_and_limits(self):
        tid=self.s.ticket('alice','Tôi muốn hỏi về đơn hàng')
        self.s.reply_ticket('admin',tid,'Shop đã kiểm tra cho bạn')
        self.assertEqual(0,len(self.s.stats('admin')['tickets']))
        with self.assertRaises(ShopError):self.s.reply_ticket('admin',tid,'Again')
        for _ in range(3):self.s.ticket('alice','Cần hỗ trợ thêm')
        with self.assertRaises(ShopError):self.s.ticket('alice','Yêu cầu thứ tư')
        with self.assertRaises(ShopError):self.s.ticket('bob','x')
        with self.assertRaises(ShopError):self.s.ticket('bob','x'*1501)

    def test_notification_retry_persists_across_restart(self):
        o=self.order()
        pending=self.s.pending_messages()
        self.assertTrue(pending)
        mid=pending[0]['id']
        self.s.mark_message(mid,False)
        self.assertNotIn(mid,[m['id'] for m in self.s.pending_messages()])
        self.now+=61
        restarted=Store(self.path,('admin',),clock=lambda:self.now)
        self.assertIn(mid,[m['id'] for m in restarted.pending_messages()])
        restarted.mark_message(mid,True)
        self.assertNotIn(mid,[m['id'] for m in restarted.pending_messages()])
        self.assertEqual(o['id'],restarted.orders('alice')[0]['id'])

    def test_history_pagination(self):
        for i in range(7):
            o=self.order(sku='ai-consult')
            self.s.cancel('alice',o['id'])
            self.now+=1
        self.assertEqual(6,len(self.s.orders('alice')))
        self.assertEqual(2,len(self.s.orders('alice',offset=5)))
        self.assertEqual(7,self.s.stats('admin')['orders'][0]['count'])


if __name__ == '__main__':
    unittest.main()
