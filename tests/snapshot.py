"""
Chụp khung camera khi đang thử robot (ảnh cho bài báo, slide). Server phải đang chạy (python web/server.py).

Mỗi lần chụp, server lưu vào logs/snapshots/:
    <giờ>_raw.png      ảnh sạch, chưa vẽ gì (làm ảnh minh họa)
    <giờ>_overlay.png  ảnh có khung xương tay và nhãn cử chỉ (minh họa AI nhận ra gì)
    snapshots.csv      một dòng mỗi lần chụp: giờ, chế độ, cử chỉ, tốc độ, lệnh robot, RTT
Giờ chụp dùng chung đồng hồ với logs/ai_*.csv và drive_*.csv.

    python tests/snapshot.py                 # người phụ bấm Enter để chụp, gõ q rồi Enter để thoát
    python tests/snapshot.py --every 3       # tự chụp mỗi 3 giây (người lái không cần chạm máy), Ctrl+C để dừng
    python tests/snapshot.py --every 2 --count 10   # chụp 10 tấm, cách nhau 2 giây
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request


def snap(url: str) -> bool:
    req = urllib.request.Request(url, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            row = json.load(r)
    except urllib.error.HTTPError as e:
        print("Lỗi:", json.load(e).get("error", e))
        return False
    except OSError as e:
        print(f"Không gọi được server ({e}). Đã chạy python web/server.py chưa?")
        return False
    print(f"{time.strftime('%H:%M:%S')}  {row['overlay']}  | chế độ {row['mode']}, cử chỉ {row['gesture'] or '-'}, "
          f"tay giao diện {row['ui_hand']}/lái {row['drive_hand']}, robot {'nối' if row['robot'] else 'chưa nối'}")
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=float, help="tự chụp mỗi N giây")
    ap.add_argument("--count", type=int, help="số tấm khi tự chụp (mặc định: tới khi Ctrl+C)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.port}/snapshot"
    print("Ảnh lưu ở logs/snapshots/")

    if args.every:
        n = 0
        try:
            while args.count is None or n < args.count:
                n += snap(url)
                time.sleep(args.every)
        except KeyboardInterrupt:
            pass
        print(f"Đã chụp {n} tấm.")
        return

    print("Enter: chụp  |  q rồi Enter: thoát")
    n = 0
    while True:
        try:
            if input().strip().lower() == "q":
                break
        except (EOFError, KeyboardInterrupt):
            break
        n += snap(url)
    print(f"Đã chụp {n} tấm.")


if __name__ == "__main__":
    main()
