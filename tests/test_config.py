from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shop.config import Config, load_env


class ConfigTest(unittest.TestCase):
    def test_missing_live_credentials_fail_clearly(self):
        errors=Config().validate()
        self.assertTrue(any('LUMORA_BOT_TOKEN' in e for e in errors))
        self.assertTrue(any('SHOP_ADMINS' in e for e in errors))
        self.assertTrue(any('SHOP_BANK' in e for e in errors))

    def test_full_peer_ids_and_live_config(self):
        binary=str(Path('.tools/lumora-bot-runner').resolve())
        with patch('shop.config.shutil.which',return_value=binary),patch('shop.config.os.access',return_value=True):
            c=replace(Config(),token='lumora_bot_TEST_FORMAT_ONLY',admins=('a'*52,),bank_name='BANK',bank_account='123',bank_holder='OWNER',binary=binary)
            self.assertEqual([],c.validate())
            self.assertTrue(replace(c,admins=('123 456 789',)).validate())
            self.assertTrue(replace(c,ttl_minutes=1).validate())

    def test_bot_can_start_without_bank_but_checkout_configuration_stays_explicit(self):
        c=replace(Config(),token='lumora_bot_TEST_FORMAT_ONLY',admins=('a'*52,))
        with patch('shop.config.shutil.which',return_value='runner'),patch('shop.config.os.access',return_value=True):
            self.assertEqual([],c.validate(require_bank=False))
            self.assertTrue(any('SHOP_BANK' in e for e in c.validate()))

    def test_environment_parsing_does_not_execute_shell_or_overwrite_environment(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'.env'
            # Test fixtures are created through pathlib, not shell evaluation.
            path.write_text('SHOP_NAME="Tên cửa hàng"\nSHOP_SUPPORT=$(touch SHOULD_NOT_EXIST)\nSHOP_BANK_NAME=file-bank\n',encoding='utf-8')
            with patch.dict(os.environ,{'SHOP_BANK_NAME':'real-env'},clear=True):
                load_env(str(path))
                self.assertEqual('Tên cửa hàng',os.environ['SHOP_NAME'])
                self.assertEqual('$(touch SHOULD_NOT_EXIST)',os.environ['SHOP_SUPPORT'])
                self.assertEqual('real-env',os.environ['SHOP_BANK_NAME'])
                self.assertFalse(Path('SHOULD_NOT_EXIST').exists())

    def test_from_env_and_missing_file(self):
        with patch.dict(os.environ,{'SHOP_ADMINS':' aaaa, bbbb ','SHOP_ORDER_TTL_MINUTES':'60'},clear=True):
            load_env('/nonexistent-lumora-shop-env')
            c=Config.from_env()
            self.assertEqual(('aaaa','bbbb'),c.admins)
            self.assertEqual(60,c.ttl_minutes)


if __name__=='__main__':
    unittest.main()
