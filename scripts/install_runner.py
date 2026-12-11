"""Download the documented release and verify its SHA-256 before making it executable."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tempfile


RELEASE = "1.0.10"
ASSETS = {
    "Linux": ("linux-x86_64", "7ee19d9a2ffe092c93fbcd7cbc140c95f5304ea7dab8e32f90f79623172f980d"),
    "Windows": ("windows-x86_64.exe", "331031d49f156dfa9bfa56b39dd49615e3753d1e41d7b74c91b27a6bedcc308a"),
    "Darwin": ("macos-universal", "3761da670bbe69c62f95f82fe75bce593be8bdc9d0eceb7896b7a421c34a6901"),
}


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify existing runner only")
    args = parser.parse_args()
    system = platform.system()
    if system not in ASSETS or (system != "Darwin" and platform.machine().lower() not in ("x86_64", "amd64")):
        parser.error("Nền tảng chưa có runner trong bản phát hành chính thức này. Xem https://getlumora.pages.dev/download/#bot-runner")
    asset, checksum = ASSETS[system]
    target_dir = Path(__file__).resolve().parent.parent / ".tools"
    target = target_dir / ("lumora-bot-runner.exe" if system == "Windows" else "lumora-bot-runner")
    if target.exists() and sha256(target) == checksum:
        if system != "Windows":
            target.chmod(0o700)
        print(f"Bot Runner {RELEASE}: SHA-256 hợp lệ · {target}")
        return
    if args.check:
        parser.error("Runner chưa tải hoặc SHA-256 không khớp.")
    if target.exists():
        parser.error("Tệp runner hiện có khác checksum. Di chuyển nó trước khi cài để tránh ghi đè.")
    target_dir.mkdir(mode=0o700, exist_ok=True)
    url = f"https://github.com/hoangtuvungcao/get_lumora/releases/download/v{RELEASE}/Lumora-bot-runner-v{RELEASE}-{asset}"
    with tempfile.TemporaryDirectory(prefix="runner-download-", dir=target_dir) as temp:
        download = Path(temp) / "runner"
        subprocess.run(["curl", "--fail", "--location", "--show-error", "--connect-timeout", "15", "--max-time", "180", "--output", str(download), url], check=True)
        if sha256(download) != checksum:
            parser.error("SHA-256 không khớp; không cài runner.")
        download.chmod(0o700)
        os.replace(download, target)
    print(f"Đã cài Bot Runner {RELEASE} và kiểm tra SHA-256 · {target}")


if __name__ == "__main__":
    main()
