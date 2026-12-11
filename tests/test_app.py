from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import uuid

from shop.app import chunks, create_app
from shop.config import Config


BUYER, ADMIN, OTHER = 'a'*52, 'b'*52, 'c'*52


class AppTest(unittest.TestCase):
    """Dispatch real SDK events; replace only the runner transport, not handlers."""
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config=replace(Config(), data_dir=self.temp.name, demo=True, admins=(ADMIN,),
                            bank_name='BANK DEMO',bank_account='123456',bank_holder='DEMO SHOP')
        self.app=create_app(self.config,local=True,rate_limit=False)
        self.addCleanup(self.app.bot.stop)
        self.app.bot.admin_peers={ADMIN}
        self.app.bot._names={BUYER:'Khách',ADMIN:'Admin'}
        self.sent=[]
        self.sdk_errors=[]
        self.app.bot.on_error(lambda ctx,e:self.sdk_errors.append(e))

        def transport(conv, cmd, args):
            self.assertEqual('send_message',cmd)
            self.assertLessEqual(len(args['text'].encode()),65536)
            buttons=args.get('buttons') or []
            self.assertLessEqual(len(buttons),8)
            for row in buttons:
                self.assertLessEqual(len(row),8)
                for button in row:
                    self.assertLessEqual(len(button['text']),64)
                    self.assertLessEqual(len(button.get('data','')),64)
            self.sent.append(dict(args))
            return {'id':uuid.uuid4().hex,'conv':conv}
        self.app.bot._send_cmd=transport

    def tearDown(self):
        self.assertEqual([],self.sdk_errors)
        self.assertFalse(any('Tạm thời chưa xử lý được' in m['text'] for m in self.sent), self.sent)

    def command(self,text,actor=BUYER):
        self.app.bot._dispatch({'event':'message','conv':'d:'+actor,'author':actor,
                                'id':uuid.uuid4().hex,'kind':'text','body':{'text':text}})

    def callback(self,data,actor=BUYER,conv=None):
        self.app.bot._dispatch({'event':'callback','msg_conv':conv or 'd:'+actor,
                               'from':actor,'msg_id':uuid.uuid4().hex,'data':data})

    def text(self,actor=BUYER):
        return '\n'.join(m['text'] for m in self.sent if m['conv']=='d:'+actor)

    def button(self,prefix,actor=BUYER):
        for m in reversed(self.sent):
            if m['conv']=='d:'+actor:
                for row in m.get('buttons') or []:
                    for b in row:
                        if b['data'].startswith(prefix):return b['data']
        self.fail('Missing button '+prefix)

    def checkout(self,sku='steam100'):
        self.command('/buy '+sku+' 1')
        token=self.button('checkout:')
        self.callback(token)
        return self.app.store.orders(BUYER)[0]['id']

    def test_end_to_end_automatic_purchase_through_sdk_and_buttons(self):
        self.command('/start')
        self.callback('shop')
        self.callback('cat:game:0')
        self.callback('product:steam100')
        self.callback('add:steam100')
        checkout=self.button('checkout:')
        self.callback(checkout)
        oid=self.app.store.orders(BUYER)[0]['id']
        self.assertIn('Nội dung chuyển khoản: '+oid,self.text())
        self.assertIn('123456',self.text())
        self.callback(checkout)  # duplicate callback must show the same order
        self.assertEqual(1,len(self.app.store.orders(BUYER)))
        self.callback('paid:'+oid)
        self.assertEqual('payment_review',self.app.store.order(BUYER,oid)['state'])
        self.assertNotIn('DEMO-STEAM100-001',self.text())
        self.command('/approve '+oid+' BANK-TXN-001',ADMIN)
        self.assertEqual('delivered',self.app.store.order(BUYER,oid)['state'])
        self.assertIn('DEMO-STEAM100-001',self.text())
        self.command('/order '+oid)
        self.command('/orders')
        self.command('/approve '+oid+' BANK-TXN-001',ADMIN)
        with self.app.store.connection() as db:
            self.assertEqual(1,db.execute('SELECT COUNT(*) FROM inventory WHERE sold=?',(oid,)).fetchone()[0])

    def test_end_to_end_manual_delivery_refund_and_stats(self):
        oid=self.checkout('ai-consult')
        self.command('/paid '+oid)
        self.command('/approve '+oid+' BANK-MANUAL',ADMIN)
        self.assertEqual('processing',self.app.store.order(BUYER,oid)['state'])
        self.command('/fulfill '+oid+' Lịch tư vấn lúc 10h ngày mai.',ADMIN)
        self.assertIn('10h ngày mai',self.text())
        self.command('/refund '+oid,ADMIN)
        self.assertEqual('refund_pending',self.app.store.order(BUYER,oid)['state'])
        self.command('/refunded '+oid+' REFUND-BANK-001',ADMIN)
        self.command('/stats',ADMIN)
        self.assertEqual('refunded',self.app.store.order(BUYER,oid)['state'])
        self.assertIn('Đã thu',self.text(ADMIN))

    def test_admin_catalog_stock_coupon_and_support_commands(self):
        self.command('/admin',ADMIN)
        self.command('/product newkey|game|New Game Key|20000|auto|Mã kích hoạt chính hãng',ADMIN)
        self.command('/stock newkey\nREAL-ONE\nREAL-TWO',ADMIN)
        self.command('/enable newkey 1',ADMIN)
        self.command('/coupon SAVE10 10 2 2099-12-31',ADMIN)
        self.command('/catalog',ADMIN)
        self.command('/buy newkey 1')
        self.command('/checkout SAVE10')
        self.assertIn('18.000 ₫',self.text())
        self.callback(self.button('checkout:'))
        oid=self.app.store.orders(BUYER)[0]['id']
        self.assertEqual(18000,self.app.store.order(BUYER,oid)['total'])
        self.command('/support '+oid+' Tôi cần tư vấn thêm')
        ticket=self.app.store.stats(ADMIN)['tickets'][0]['id']
        self.command('/queue',ADMIN)
        self.command('/reply '+ticket+' Shop đã nhận yêu cầu của bạn.',ADMIN)
        self.command('/allorders',ADMIN)
        self.callback('allorders:0',ADMIN)
        self.assertIn('Shop đã nhận yêu cầu',self.text())
        self.assertNotIn('REAL-ONE',self.text(ADMIN))

    def test_missing_bank_blocks_checkout_until_admin_configures_and_orders_keep_snapshot(self):
        self.app.config=replace(self.config,bank_name='',bank_account='',bank_holder='')
        self.command('/buy steam100')
        token=self.button('checkout:')
        self.callback(token)
        self.assertEqual([],self.app.store.orders(BUYER))
        self.assertIn('chưa cấu hình thanh toán',self.text())
        self.command('/bank Bank|123456|Owner',OTHER)
        self.assertEqual({},self.app.store.bank())
        self.command('/bank',ADMIN)
        self.command('/bank Bank|123456|Owner',ADMIN)
        self.callback(token)
        oid=self.app.store.orders(BUYER)[0]['id']
        self.command('/bank New Bank|DEMO-ACCOUNT-TWO|New Owner',ADMIN)
        self.sent.clear()
        self.command('/order '+oid)
        self.assertIn('123456',self.text())
        self.assertNotIn('DEMO-ACCOUNT-TWO',self.text())
        self.assertEqual('123456',self.app.store.order(BUYER,oid)['bank']['account'])

    def test_permission_checks_apply_to_admin_commands_and_callbacks(self):
        oid=self.checkout()
        self.command('/approve '+oid+' FAKE-REF',OTHER)
        self.command('/catalog',OTHER)
        self.callback('allorders:0',OTHER)
        self.callback('order:'+oid,OTHER)
        self.callback('paid:'+oid,OTHER)
        self.callback('cancelyes:'+oid,OTHER)
        self.assertEqual('awaiting_payment',self.app.store.order(BUYER,oid)['state'])
        self.assertIn('không có quyền',self.text(OTHER))
        self.assertNotIn('123456',self.text(OTHER))

    def test_callbacks_from_groups_cannot_leak_orders_or_codes(self):
        oid=self.checkout()
        self.sent.clear()
        self.callback('order:'+oid,conv='g:'+'1'*32)
        self.assertEqual(1,len(self.sent))
        self.assertIn('nhắn riêng',self.sent[0]['text'])
        self.assertNotIn('123456',self.sent[0]['text'])

    def test_callback_sender_must_match_private_conversation(self):
        oid=self.checkout()
        self.sent.clear()
        self.callback('order:'+oid,actor=OTHER,conv='d:'+BUYER)
        self.assertEqual([],self.sent)

    def test_cancel_button_requires_confirmation(self):
        oid=self.checkout()
        self.callback('cancelask:'+oid)
        self.assertEqual('awaiting_payment',self.app.store.order(BUYER,oid)['state'])
        self.callback(self.button('cancelyes:'))
        self.assertEqual('cancelled',self.app.store.order(BUYER,oid)['state'])
        self.assertEqual(5,self.app.store.product('steam100')['stock'])

    def test_cart_editing_help_terms_and_identity(self):
        self.command('/whoami')
        self.assertIn(BUYER,self.text())
        self.command('/buy steam100 2')
        self.command('/remove steam100')
        self.assertFalse(self.app.store.quote(BUYER)['items'])
        self.command('/buy ai-consult')
        self.callback('clear')
        self.assertTrue(self.app.store.quote(BUYER)['items'])
        self.callback('clearyes')
        self.command('/clear')
        self.command('/help')
        self.callback('help')
        self.command('/terms')
        self.callback('terms')
        self.callback('support')
        self.assertIn('Điều khoản mua hàng',self.text())

    def test_invalid_inputs_never_mutate_orders(self):
        commands=['/buy','/buy steam100 -1','/buy badsku','/buy steam100 100000000000000000',
                  '/remove','/order','/paid MISSING','/cancel MISSING','/unknown','Xin chào',
                  '/support x','/checkout BADCOUPON']
        for cmd in commands:self.command(cmd)
        for data in ['','checkout:missing','cat:unknown:0','cat:game:-1','orders:nan','nothing:foo']:
            self.callback(data)
        self.assertEqual([],self.app.store.orders(BUYER))

    def test_admin_invalid_syntax_returns_guidance(self):
        for cmd in ['/product invalid','/enable','/stock steam100','/coupon TEST 10 1 wrong',
                    '/coupon','/approve','/fulfill','/refunded','/reply']:
            self.command(cmd,ADMIN)
        self.assertIn('Dùng /product',self.text(ADMIN))
        self.assertIn('Ngày hết hạn',self.text(ADMIN))

    def test_new_user_and_file_events(self):
        self.app.bot._dispatch({'event':'bot_user','peer':BUYER,'name':'Khách mới'})
        self.app.bot._dispatch({'event':'message','conv':'d:'+BUYER,'author':BUYER,
                                'id':uuid.uuid4().hex,'kind':'file',
                                'body':{'file_id':uuid.uuid4().hex,'name':'payment.png','size':123}})
        self.assertIn('CHẾ ĐỘ DEMO',self.text())
        self.assertIn('chưa nhận đơn qua tệp',self.text())

    def test_product_and_order_pagination_respects_lumora_button_limits(self):
        for i in range(7):
            self.app.store.upsert_product(ADMIN,f'game{i}','game',f'Game {i}',1000,'manual','Description')
            self.app.store.enable(ADMIN,f'game{i}','1')
        self.callback('cat:game:0')
        self.callback(self.button('cat:game:1'))
        self.callback('cat:game:0')
        self.callback('cat:other:0')
        for i in range(7):
            oid=self.checkout('ai-consult')
            self.command('/cancel '+oid)
        self.command('/orders')
        self.callback(self.button('orders:1'))
        self.callback('orders:0')

    def test_rate_limit_stops_excessive_messages(self):
        self.app.rate_limit=True
        for _ in range(50):self.command('/whoami')
        self.assertEqual(41,len(self.sent))
        self.assertIn('thao tác quá nhanh',self.sent[-1]['text'])

    def test_failed_outbox_delivery_is_durable_and_retryable(self):
        real_transport=self.app.bot._send_cmd
        failed_once=[False]
        def fail_admin(conv,cmd,args):
            if conv=='d:'+ADMIN and not failed_once[0]:
                failed_once[0]=True
                raise ConnectionError('simulated offline admin')
            return real_transport(conv,cmd,args)
        self.app.bot._send_cmd=fail_admin
        with self.assertLogs('lumora_shop',level='WARNING'):
            oid=self.checkout()
        with self.app.store.connection(True) as db:
            row=db.execute('SELECT * FROM outbox WHERE sent=0').fetchone()
            self.assertEqual(1,row['attempts'])
            db.execute('UPDATE outbox SET next_attempt=0 WHERE id=?',(row['id'],))
        self.app.flush_outbox()
        self.assertIn(oid,self.text(ADMIN))
        with self.app.store.connection() as db:
            self.assertEqual(0,db.execute('SELECT COUNT(*) FROM outbox WHERE sent=0').fetchone()[0])

    def test_large_unicode_deliveries_stay_within_api_limits(self):
        payload='😀'*500
        self.app.store.upsert_product(ADMIN,'longkeys','game','Long keys',1000,'auto','Long keys test')
        self.app.store.stock(ADMIN,'longkeys',[f'{i}-{payload}' for i in range(99)])
        self.app.store.enable(ADMIN,'longkeys','1')
        self.command('/buy longkeys 99')
        self.callback(self.button('checkout:'))
        oid=self.app.store.orders(BUYER)[0]['id']
        self.command('/paid '+oid)
        self.command('/approve '+oid+' BANK-LONG',ADMIN)
        self.command('/order '+oid)
        delivered=self.app.store.order(BUYER,oid)['delivery']
        self.assertEqual(99,delivered.count(payload))
        self.assertGreater(len(self.sent),10)

    def test_demo_ignores_ambient_production_token(self):
        with TemporaryDirectory() as d, patch.dict('os.environ',{'LUMORA_BOT_TOKEN':'lumora_bot_NOT_FOR_DEMO'}):
            app=create_app(replace(self.config,data_dir=d),local=True)
            try:self.assertIsNone(app.bot.token)
            finally:app.bot.stop()

    def test_message_chunking_preserves_contents(self):
        original=('Nội dung\n'*3000)+'😀'*15000
        parts=list(chunks(original))
        self.assertTrue(all(len(p.encode())<=48000 for p in parts))
        self.assertEqual(original.replace('\n',''),''.join(parts).replace('\n',''))


if __name__=='__main__':
    unittest.main()
