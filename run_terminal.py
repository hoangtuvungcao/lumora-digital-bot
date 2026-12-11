"""Run in the terminal and stop the bot when this IDE process exits (Linux)."""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys


IDE_NAMES = {"code", "code-insiders", "antigravity-ide", "cursor", "windsurf"}


def process_info(pid):
    """Read PID identity and parent without exposing process arguments or secrets."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        left, right = stat.index("("), stat.rindex(")")
        fields = stat[right+2:].split()
        if fields[0] == "Z":
            return None
        return {"pid": pid, "name": stat[left+1:right], "ppid": int(fields[1]), "started": fields[19]}
    except (OSError, ValueError, IndexError):
        return None


def find_ide():
    pid = os.getppid()
    for _ in range(32):
        info = process_info(pid)
        if not info:
            break
        if info["name"].lower() in IDE_NAMES:
            return info
        pid = info["ppid"]
        if pid <= 1:
            break
    try:
        fallback = int(os.environ.get("VSCODE_PID", "0"))
    except ValueError:
        return None
    info = process_info(fallback) if fallback > 1 else None
    return info if info and info["name"].lower() in IDE_NAMES else None


def still_running(identity):
    current = process_info(identity["pid"])
    return current is not None and current["started"] == identity["started"]


def stop_child(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=30)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap", action="store_true", help="Chỉ lấy /whoami, chưa mở bán")
    args = parser.parse_args()
    identity = find_ide()
    if not identity:
        parser.error("Không tìm thấy VS Code / IDE trên Linux. Hãy chạy lệnh trong terminal tích hợp của IDE.")
    root = Path(__file__).resolve().parent
    command = [sys.executable, str(root / "bot.py")]
    if args.bootstrap:
        command.append("--bootstrap")
    print(f"Chạy trong terminal · theo dõi IDE PID {identity['pid']}. Đóng IDE hoặc Ctrl+C sẽ dừng bot.", flush=True)
    # Same terminal process group: terminal close also reaches the SDK via SIGHUP.
    child = subprocess.Popen(command, cwd=root)
    stopping = False

    def on_signal(*_):
        nonlocal stopping
        stopping = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    try:
        while child.poll() is None:
            if stopping or not still_running(identity):
                print("Terminal / IDE đã đóng: đang dừng bot.", flush=True)
                stop_child(child)
                return 0
            try:
                return child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        return child.returncode
    finally:
        stop_child(child)


if __name__ == "__main__":
    sys.exit(main())
