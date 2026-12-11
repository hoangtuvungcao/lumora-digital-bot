"""Terminal simulator: real SDK dispatch and shop logic, isolated fake transport."""
from dataclasses import replace
import os
from tempfile import TemporaryDirectory
import uuid

from shop.app import create_app
from shop.config import Config


BUYER = "a" * 52
ADMIN = "b" * 52


def main():
    os.umask(0o077)
    with TemporaryDirectory(prefix="lumora-shop-demo-") as temp:
        config = replace(Config(), data_dir=temp, demo=True, admins=(ADMIN,),
                         bank_name="NGÂN HÀNG DEMO", bank_account="KHONG-CHUYEN-TIEN", bank_holder="DEMO")
        app = create_app(config, local=True, rate_limit=False)
        app.bot.admin_peers = {ADMIN}
        app.bot._names = {BUYER: "Khách demo", ADMIN: "Quản trị demo"}
        buttons = []

        def send(conv, text, buttons=None, **kwargs):
            receiver = "QUẢN TRỊ" if conv == "d:"+ADMIN else "KHÁCH"
            print(f"\n[Bot → {receiver}]\n{text}")
            if buttons:
                for row in buttons:
                    for label, data in row:
                        choices.append((label, data))
                        print(f"  [{len(choices)}] {label}")
            return {"id": uuid.uuid4().hex, "conv": conv}

        app.bot.send = send
        choices = buttons
        actor = BUYER
        print("DEMO CỤC BỘ · không kết nối Lumora · không nhận tiền thật.")
        print("Nhập lệnh /start, /shop, /buy steam100 1; số để bấm nút.")
        print(":admin / :buyer đổi vai; :quit thoát. Dữ liệu demo tự xóa khi thoát.")
        try:
            while True:
                line = input("\n"+("admin" if actor == ADMIN else "khách")+"> ").strip()
                if line == ":quit":
                    break
                if line in (":admin", ":buyer"):
                    actor = ADMIN if line == ":admin" else BUYER
                    continue
                if not line:
                    continue
                if line.isdigit():
                    idx = int(line)-1
                    if not 0 <= idx < len(choices):
                        print("Số nút không hợp lệ.")
                        continue
                    _, data = choices[idx]
                    app.bot._dispatch({"event": "callback", "msg_conv": "d:"+actor,
                                       "from": actor, "msg_id": "demo-message", "data": data})
                else:
                    app.bot._dispatch({"event": "message", "conv": "d:"+actor, "from": actor,
                                       "id": uuid.uuid4().hex, "kind": "text", "body": {"text": line}})
        except (EOFError, KeyboardInterrupt):
            print("\nĐã dừng demo.")
        finally:
            app.bot.stop()


if __name__ == "__main__":
    main()
