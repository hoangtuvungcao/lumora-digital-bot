"""Opt-in smoke test against the verified official native runner, offline."""
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from shop.app import create_app
from shop.config import Config
from scripts.install_runner import ASSETS, sha256


@unittest.skipUnless(os.getenv('RUN_REAL_RUNNER')=='1','Đặt RUN_REAL_RUNNER=1 để chạy native Bot Runner')
class NativeRunnerTest(unittest.TestCase):
    def test_offline_start_sdk_command_sync_messages_buttons_and_restart(self):
        binary=Path('.tools/lumora-bot-runner').resolve()
        self.assertEqual(ASSETS['Linux'][1],sha256(binary))
        with TemporaryDirectory(prefix='lumora-native-smoke-') as d:
            c=replace(Config(),data_dir=d,binary=str(binary),demo=True)
            peer=None
            for attempt in range(2):
                app=create_app(c,local=True)
                app.bot.extra+=['--no-nostr','--no-dht','--no-upnp','--port','0']
                app.bot.auto_restart=False
                try:
                    app.bot.start()
                    me=app.bot.call('me')
                    self.assertEqual(52,len(me['peer']))
                    if peer is not None:self.assertEqual(peer,me['peer'])
                    peer=me['peer']
                    msg=app.bot.send('s:me','Kiểm thử Bot Runner thật · '+str(attempt),buttons=[[('Cửa hàng','shop')]])
                    self.assertEqual('shop',msg['meta']['buttons'][0][0]['data'])
                    saved=app.bot.messages('s:me')
                    self.assertIn(msg['id'],[m['id'] for m in saved])
                    self.assertEqual([],app.bot.users())
                finally:
                    proc=app.bot._proc
                    app.bot.stop()
                    if proc:
                        self.assertIsNotNone(proc.poll())
                        for stream in (proc.stdin,proc.stdout,proc.stderr):
                            if stream and not stream.closed:stream.close()


if __name__=='__main__':
    unittest.main()
