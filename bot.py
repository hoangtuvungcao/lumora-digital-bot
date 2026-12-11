"""Production entry point. Use demo.py for a credential-free local demo."""
import argparse
import logging
import os
from pathlib import Path
import sys

from shop.config import Config, load_env


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Bot bán dịch vụ số trên Lumora")
    parser.add_argument("--check", action="store_true", help="Kiểm tra cấu hình, không kết nối Lumora")
    parser.add_argument("--bootstrap", action="store_true", help="Chạy với token để lấy /whoami, chưa mở bán")
    args = parser.parse_args()
    try:
        load_env()
        config = Config.from_env()
    except (ValueError, OSError) as exc:
        print("Không đọc được cấu hình: " + str(exc), file=sys.stderr)
        return 1
    # Bank details can be configured by the owner in chat; checkout stays blocked
    # until complete. Token and admin identity are still required to run normally.
    errors = config.validate(require_bank=False)
    if args.bootstrap:
        errors = [e for e in errors if "SHOP_ADMINS" not in e and "SHOP_BANK" not in e]
    if errors:
        print("Cần hoàn tất cấu hình:\n- " + "\n- ".join(errors), file=sys.stderr)
        return 1
    if args.check:
        print("Cấu hình kết nối hợp lệ. Chưa kiểm tra token với mạng Lumora. Thông tin ngân hàng được kiểm tra khi đặt đơn; quản trị dùng /bank để cấu hình.")
        return 0
    from shop.app import create_app
    Path(config.data_dir).mkdir(mode=0o700, parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app = create_app(config)
    if args.bootstrap:
        # No products may be ordered while discovering the owner's peer ID.
        @app.bot.middleware
        def setup_only(ctx, next_handler):
            if ctx.command not in ("whoami", "start", "help") or ctx.kind == "callback":
                ctx.reply("Bot đang cấu hình. Gửi /whoami để lấy peer ID, rồi điền SHOP_ADMINS và khởi động lại bot.")
                return
            return next_handler()
        print("Chế độ cấu hình: nhắn /whoami cho bot, điền SHOP_ADMINS trong .env, rồi chạy lại không có --bootstrap.", flush=True)
    try:
        app.bot.run()
    finally:
        app.bot.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
