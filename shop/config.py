from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil


def load_env(path: str = ".env") -> None:
    """Read literal KEY=value pairs; never evaluate shell expressions."""
    file = Path(path)
    if not file.is_file():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip().replace("_", "").isalnum():
            raise ValueError("Dòng không hợp lệ trong .env")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Config:
    name: str = "Lumora Digital"
    data_dir: str = "data"
    token: str = ""
    binary: str = ".tools/lumora-bot-runner"
    admins: tuple[str, ...] = ()
    bank_name: str = ""
    bank_account: str = ""
    bank_holder: str = ""
    support: str = "Gửi /support nội dung để mở yêu cầu hỗ trợ."
    ttl_minutes: int = 30
    demo: bool = False

    @classmethod
    def from_env(cls):
        return cls(
            name=os.getenv("SHOP_NAME", "Lumora Digital"),
            data_dir=os.getenv("SHOP_DATA_DIR", "data"),
            token=os.getenv("LUMORA_BOT_TOKEN", ""),
            binary=os.getenv("LUMORAD", ".tools/lumora-bot-runner"),
            admins=tuple(x.strip() for x in os.getenv("SHOP_ADMINS", "").split(",") if x.strip()),
            bank_name=os.getenv("SHOP_BANK_NAME", ""),
            bank_account=os.getenv("SHOP_BANK_ACCOUNT", ""),
            bank_holder=os.getenv("SHOP_BANK_HOLDER", ""),
            support=os.getenv("SHOP_SUPPORT", cls.support),
            ttl_minutes=int(os.getenv("SHOP_ORDER_TTL_MINUTES", "30")),
        )

    def validate(self, live: bool = True, require_bank: bool = True) -> list[str]:
        errors = []
        if not 5 <= self.ttl_minutes <= 1440:
            errors.append("SHOP_ORDER_TTL_MINUTES phải từ 5 đến 1440.")
        if live:
            if not self.token.startswith("lumora_bot_") or self.token == "lumora_bot_...":
                errors.append("Chưa đặt LUMORA_BOT_TOKEN thật từ Xưởng Bot.")
            if not self.admins:
                errors.append("Chưa đặt SHOP_ADMINS (peer ID đầy đủ từ /whoami).")
            if any(not re.fullmatch(r"[a-z2-7]{52}", x) for x in self.admins):
                errors.append("SHOP_ADMINS phải là peer ID đầy đủ 52 ký tự từ /whoami, không phải mã 9 số.")
            if require_bank and not all((self.bank_name.strip(), self.bank_account.strip(), self.bank_holder.strip())):
                errors.append("Chưa điền đủ thông tin ngân hàng SHOP_BANK_*.")
            runner = shutil.which(self.binary)
            if not runner or not os.access(runner, os.X_OK):
                errors.append("Chưa có Bot Runner thực thi được; chạy python scripts/install_runner.py.")
        return errors
