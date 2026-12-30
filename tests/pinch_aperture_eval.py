"""
Đo độ mở ngón cái - ngón trỏ trên bàn tay THẬT, để chọn cách chỉnh tốc độ bằng độ mở hai ngón.

    python tests/pinch_aperture_eval.py                    # đo đủ 3 phần, có cửa sổ hướng dẫn
    python tests/pinch_aperture_eval.py --label ban_ngay --exit-trials 8
    python tests/pinch_aperture_eval.py --parts A,C        # chỉ đo phần A và C
    python tests/pinch_aperture_eval.py --analyze logs/pinch_eval_thuc_20261230_101500   # tính lại từ dữ liệu đã ghi
    CAMERA_INDEX=1 python tests/pinch_aperture_eval.py

Tắt server.py trước (camera chỉ mở được bởi một chương trình). Ngồi như lúc dùng thật, CHỈ MỘT bàn tay trong khung
(tay phải, tay điều khiển giao diện). Tư thế đo: duỗi ngón cái và ngón trỏ, gập ba ngón còn lại (hình chữ L / chữ C).
Cửa sổ camera hiện lời nhắc, đếm ngược và độ mở đang đo; terminal in cùng lời nhắc. Không cần chạm chuột hay bàn phím
(phím q trên cửa sổ để dừng sớm).

Camera giống server: thu 1280x720, AI chạy trên bản thu về rộng 640 px, nên số pixel so được với log của server.

Bốn cách đo độ mở được so cùng lúc:
    d_px     khoảng cách đầu cái (4) - đầu trỏ (8), pixel ảnh 640 px      (phụ thuộc khoảng cách tới camera)
    a_norm   d_px / (cổ tay 0 - gốc ngón giữa 9), cùng ảnh              (chia cho cỡ bàn tay trên ảnh)
    d_mm     cùng khoảng cách nhưng trong hand_world_landmarks (mét -> mm, MediaPipe ước lượng 3D)
    a_world  d_mm / (cổ tay - gốc ngón giữa) trong world landmarks

Phần A - nhiễu và số nấc: tư thế trỏ thường (ngón cái gập, để đặt ngưỡng phân biệt với tư thế L), rồi giữ yên ở
    các độ mở khép / nhỏ / vừa / hết cỡ, và lặp lại "vừa" 3 lần (người có lặp lại được cùng một độ mở không).
    Số nấc dùng được ~ (hết cỡ - khép) / (4 * độ lệch chuẩn hiệu dụng).
Phần B - độ bất biến: giữ nguyên độ mở, (1) đưa tay lại gần rồi ra xa camera, (2) nghiêng / xoay cổ tay.
    Cách đo có hệ số biến thiên (CV = sd / trung bình) nhỏ nhất là cách ít bị khoảng cách và góc tay ảnh hưởng nhất.
Phần C - biến dạng lúc thoát: giữ yên một độ mở rồi thoát (rút tay ra khỏi khung, hoặc hạ tay / nắm tay lại).
    Đo độ mở trôi bao nhiêu và trôi sớm bao lâu TRƯỚC khi hệ thống nhận ra là đã thoát (mất tay, hoặc tư thế đổi
    3 khung liền như ai/ui/cursor.py). Con số này cho cửa sổ nhìn lại cần có khi chốt giá trị.
Phát lại: chạy ai/ui/pinch_speed.py (PinchSpeed, đúng bản server dùng với PINCH_SPEED=1) trên các khung đã ghi:
    có vào được chế độ không, giữ yên có nhảy nấc không, và lúc thoát tốc độ có bị đổi không.

Kết quả lưu vào logs/pinch_eval_<nhãn>_<giờ>/: frames.csv (mọi khung hình), steps.json (các bước và mốc thời gian),
summary.json (các số ở trên). --analyze đọc lại thư mục đó, đổi ngưỡng phân tích không cần đo lại.
"""
import argparse
import csv
import json
import math
import os
import statistics as st
import sys
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ai.camera import Camera  # noqa: E402
from ai.hands import Hand, HandTracker, draw_hand, extended_fingers  # noqa: E402
from ai.ui.pinch_speed import PinchSpeed, aperture  # noqa: E402

WRIST, THUMB_TIP, INDEX_TIP, MIDDLE_MCP = 0, 4, 8, 9
DETECT_WIDTH = 640          # như web/server.py
DEBOUNCE = 3                # khung liền để xác nhận đổi tư thế, như Cursor(debounce=3)
METRICS = ["a_norm", "a_world", "d_px", "d_mm"]
FIELDS = ["t", "step", "trel", "hands", "ext", "pose_ok", "d_px", "palm_px", "a_norm", "d_mm", "palm_mm", "a_world",
          "thumb_out", "wrist_x", "wrist_y", "pts"]   # pts: 21 điểm (x, y) ảnh 640 px, để phát lại / phân tích kiểu khác

# Các bước đo. kind: hold = giữ yên secs giây (bỏ 1 giây đầu), move = giữ độ mở nhưng di tay, exit = phần C.
STEPS_A = [
    ("A_point", "hold", "Tư thế TRỎ bình thường: chỉ ngón trỏ, ngón cái GẬP vào lòng bàn tay", 5),
    ("A_closed", "hold", "Khép: đầu ngón cái CHẠM đầu ngón trỏ, giữ yên", 5),
    ("A_small", "hold", "Mở NHỎ (khoảng 1/3 cỡ tối đa), giữ yên", 5),
    ("A_mid1", "hold", "Mở VỪA (khoảng 2/3), giữ yên", 5),
    ("A_max", "hold", "Mở HẾT CỠ, giữ yên", 5),
    ("A_relax1", "rest", "Thả lỏng tay, lắc nhẹ", 3),
    ("A_mid2", "hold", "Lại mở VỪA (2/3) như lúc nãy, giữ yên", 5),
    ("A_relax2", "rest", "Thả lỏng tay, lắc nhẹ", 3),
    ("A_mid3", "hold", "Mở VỪA (2/3) lần nữa, giữ yên", 5),
]
STEPS_B = [
    ("B_depth", "move", "Giữ NGUYÊN độ mở vừa; đưa tay từ từ LẠI GẦN rồi RA XA camera", 8),
    ("B_tilt", "move", "Giữ NGUYÊN độ mở vừa; NGHIÊNG / XOAY cổ tay qua lại chậm", 8),
]
EXIT_METHODS = [("rut", "RÚT TAY ra khỏi khung hình"), ("ha", "HẠ TAY xuống / nắm tay lại")]
STABLE_S = 1.0              # phần C: độ mở phải đứng yên chừng này trước khi được nhắc thoát
STABLE_TOL = 0.06           # ... trong khoảng +-STABLE_TOL quanh trung bình (đơn vị a_norm)
EXIT_REC_S = 2.5            # ghi tiếp chừng này sau lời nhắc thoát


def say(msg):
    print(msg, flush=True)


# ---------- đo ----------
class WorldTracker(HandTracker):
    """HandTracker có thêm world landmarks (mét). Dùng lại model và cài đặt của ai/hands.py."""

    def detect_world(self, frame_bgr):
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        ts = max(int(time.monotonic() * 1000), self._last_ts + 1)
        self._last_ts = ts
        res = self._landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        out = []
        for pts, wpts, cats in zip(res.hand_landmarks, res.hand_world_landmarks, res.handedness):
            hand = Hand(pts=[(p.x * w, p.y * h) for p in pts], label=cats[0].category_name)
            out.append((hand, [(p.x, p.y, p.z) for p in wpts]))
        return out


def measure(hand, world):
    """Một bàn tay -> các số đo độ mở (dict)."""
    p = hand.pts
    d_px = math.dist(p[THUMB_TIP], p[INDEX_TIP])
    palm_px = math.dist(p[WRIST], p[MIDDLE_MCP])
    d_mm = 1000 * math.dist(world[THUMB_TIP], world[INDEX_TIP])
    palm_mm = 1000 * math.dist(world[WRIST], world[MIDDLE_MCP])
    ext = extended_fingers(p)
    return {"thumb_out": aperture(p)[1], "pts": json.dumps([round(c, 1) for xy in p for c in xy]),"ext": "+".join(sorted(ext)), "pose_ok": int(ext == {"index"}),
            "d_px": d_px, "palm_px": palm_px, "a_norm": d_px / palm_px if palm_px else float("nan"),
            "d_mm": d_mm, "palm_mm": palm_mm, "a_world": d_mm / palm_mm if palm_mm else float("nan"),
            "wrist_x": p[WRIST][0], "wrist_y": p[WRIST][1]}


class Rig:
    """Camera như server, dò tay, vẽ cửa sổ hướng dẫn. step() -> một dòng dữ liệu hoặc None."""

    def __init__(self, window=True):
        self.cam = Camera(index=int(os.environ.get("CAMERA_INDEX", "0")), width=1280, height=720, fps=30,
                          mirror=True).start()
        self.tr = WorldTracker()
        self.window = window
        self.font = self._font()
        self.last = -1
        self.t0 = time.monotonic()
        self.prompt, self.sub = "", ""
        self.stop = False

    @staticmethod
    def _font():
        try:
            from PIL import ImageFont
            for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                      "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
                if Path(f).exists():
                    return ImageFont.truetype(f, 26), ImageFont.truetype(f, 20)
        except ImportError:
            pass
        return None

    def step(self, step_id="", t_step=0.0):
        self.last, frame = self.cam.read(self.last, 1.0)
        if frame is None:
            return None
        t = time.monotonic() - self.t0
        fh, fw = frame.shape[:2]
        small = cv2.resize(frame, (DETECT_WIDTH, round(fh * DETECT_WIDTH / fw)), interpolation=cv2.INTER_AREA) \
            if fw > DETECT_WIDTH else frame
        found = self.tr.detect_world(small)
        row = {k: "" for k in FIELDS}
        row.update(t=t, step=step_id, trel=t - t_step, hands=len(found))
        if found:
            # nhiều tay: lấy tay lớn nhất trên ảnh (gần camera nhất)
            hand, world = max(found, key=lambda hw: math.dist(hw[0].pts[WRIST], hw[0].pts[MIDDLE_MCP]))
            row.update(measure(hand, world))
        if self.window:
            self._show(small, found, row)
        return row

    def _show(self, img, found, row):
        img = img.copy()
        for hand, _ in found:
            draw_hand(img, hand, "ui")
        if found:
            hand = max(found, key=lambda hw: math.dist(hw[0].pts[WRIST], hw[0].pts[MIDDLE_MCP]))[0]
            a, b = (tuple(map(int, hand.pts[i])) for i in (THUMB_TIP, INDEX_TIP))
            cv2.line(img, a, b, (0, 255, 255) if row["pose_ok"] else (0, 0, 255), 3)
        img = cv2.resize(img, None, fx=1.5, fy=1.5)
        h, w = img.shape[:2]
        cv2.rectangle(img, (0, 0), (w, 78), (0, 0, 0), -1)
        cv2.rectangle(img, (0, h - 40), (w, h), (0, 0, 0), -1)
        if row["hands"]:
            # thanh độ mở: a_norm 0..2 phủ hết chiều rộng
            frac = max(0.0, min(1.0, row["a_norm"] / 2.0))
            cv2.rectangle(img, (10, h - 30), (10 + int((w - 20) * frac), h - 12), (0, 200, 255), -1)
            status = f"a_norm {row['a_norm']:.2f}   a_world {row['a_world']:.2f}   {row['d_mm']:.0f} mm   " \
                     f"tư thế {'ĐÚNG' if row['pose_ok'] else 'sai (' + (row['ext'] or 'không ngón') + ')'}"
        else:
            status = "không thấy tay"
        img = self._text(img, [(self.prompt, (12, 8), 0, (255, 255, 255)), (self.sub, (12, 44), 1, (0, 220, 255)),
                               (status, (12, h - 66), 1, (255, 255, 255))])
        cv2.imshow("pinch_aperture_eval", img)
        if (cv2.waitKey(1) & 0xFF) == ord("q"):
            self.stop = True

    def _text(self, img, items):
        if self.font is None:  # không có Pillow: chữ không dấu bằng OpenCV
            for s, (x, y), size, col in items:
                cv2.putText(img, s.encode("ascii", "ignore").decode(), (x, y + 24), cv2.FONT_HERSHEY_SIMPLEX,
                            0.8 if size == 0 else 0.6, col[::-1], 2)
            return img
        from PIL import Image, ImageDraw
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        dr = ImageDraw.Draw(pil)
        for s, xy, size, col in items:
            dr.text(xy, s, font=self.font[size], fill=col, stroke_width=2, stroke_fill=(0, 0, 0))
        return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)

    def close(self):
        self.cam.stop()
        self.tr.close()
        if self.window:
            cv2.destroyAllWindows()


def countdown(rig, rows, text, secs=3):
    rig.prompt = text
    say(text)
    t_end = time.monotonic() + secs
    while time.monotonic() < t_end and not rig.stop:
        rig.sub = f"chuẩn bị... {math.ceil(t_end - time.monotonic())}"
        rig.step()


def run_timed(rig, rows, sid, kind, text, secs):
    countdown(rig, rows, text, 3 if kind != "rest" else 0)
    t_step = time.monotonic() - rig.t0
    t_end = time.monotonic() + secs
    say(f"  {'ĐO' if kind != 'rest' else 'nghỉ'} {secs} s")
    while time.monotonic() < t_end and not rig.stop:
        rig.sub = f"{'ĐANG ĐO' if kind != 'rest' else 'nghỉ'}  {t_end - time.monotonic():.1f} s"
        r = rig.step(sid, t_step)
        if r:
            rows.append(r)
    return {"id": sid, "kind": kind, "text": text, "t_start": t_step, "secs": secs}


def run_exit(rig, rows, n, method, how):
    sid = f"C{n:02d}_{method}"
    rig.prompt = f"Lần thoát {n}: mở tới mức bất kỳ và GIỮ YÊN (đúng tư thế L)"
    say(rig.prompt)
    t_step = time.monotonic() - rig.t0
    win, t_limit = [], time.monotonic() + 25
    while time.monotonic() < t_limit and not rig.stop:  # chờ độ mở đứng yên STABLE_S giây
        r = rig.step(sid, t_step)
        if not r:
            continue
        rows.append(r)
        win = [q for q in win if r["t"] - q["t"] <= STABLE_S] + [r]
        ok = [q for q in win if q["hands"] and q["pose_ok"]]
        rig.sub = "chờ tay đứng yên..."
        if len(ok) == len(win) and win[-1]["t"] - win[0]["t"] >= STABLE_S - 0.1:
            m = st.mean(q["a_norm"] for q in ok)
            if max(abs(q["a_norm"] - m) for q in ok) <= STABLE_TOL:
                break
    else:
        say("  tay không đứng yên đủ lâu, bỏ lần này")
        return None
    t_prompt = time.monotonic() - rig.t0
    rig.prompt = f">>> {how} NGAY <<<"
    say("  " + rig.prompt)
    t_end = time.monotonic() + EXIT_REC_S
    while time.monotonic() < t_end and not rig.stop:
        rig.sub = ""
        r = rig.step(sid, t_step)
        if r:
            rows.append(r)
    countdown(rig, rows, "Đưa tay trở lại khung hình", 2)
    return {"id": sid, "kind": "exit", "method": method, "text": how, "t_start": t_step, "t_prompt": t_prompt}


# ---------- phân tích ----------
def num(r, k):
    v = r.get(k, "")
    return float(v) if v not in ("", None) else None


def sd(v):
    return st.pstdev(v) if len(v) > 1 else float("nan")


def hold_frames(rows, sid, skip=1.0):
    return [r for r in rows if r["step"] == sid and float(r["trel"]) >= skip and int(r["hands"]) and int(r["pose_ok"])]


def analyze(rows, steps):
    by_id = {s["id"]: s for s in steps}
    out = {"frames": len(rows)}
    ts = [float(r["t"]) for r in rows]
    if len(ts) > 1:
        out["fps"] = round((len(ts) - 1) / (ts[-1] - ts[0]), 1)

    # Phần A
    holds = {}
    for sid in ("A_closed", "A_small", "A_mid1", "A_max", "A_mid2", "A_mid3"):
        if sid not in by_id:
            continue
        fr = hold_frames(rows, sid)
        if sid == "A_closed":  # khép chạm: ngón trỏ có thể cong, tư thế không còn "chỉ trỏ" -> không lọc tư thế
            fr = [r for r in rows if r["step"] == sid and float(r["trel"]) >= 1.0 and int(r["hands"])]
        holds[sid] = {"n": len(fr), **{m: {"mean": st.mean(v), "sd": sd(v)} for m in METRICS
                                       if (v := [num(r, m) for r in fr if num(r, m) is not None])}}
        holds[sid]["pose_ok_share"] = round(
            st.mean(int(r["pose_ok"]) for r in rows if r["step"] == sid and int(r["hands"])) or 0, 2) \
            if any(r["step"] == sid and int(r["hands"]) for r in rows) else 0
    out["A_holds"] = holds
    if all(k in holds and holds[k]["n"] >= 10 for k in ("A_closed", "A_max")):
        levels = {}
        for m in METRICS:
            noise = [holds[k][m]["sd"] for k in ("A_small", "A_mid1", "A_max", "A_mid2", "A_mid3")
                     if k in holds and m in holds[k]]
            mids = [holds[k][m]["mean"] for k in ("A_mid1", "A_mid2", "A_mid3") if k in holds and m in holds[k]]
            rng = holds["A_max"][m]["mean"] - holds["A_closed"][m]["mean"]
            noise_sd = math.sqrt(st.mean(s * s for s in noise)) if noise else float("nan")
            rep_sd = sd(mids) if len(mids) >= 2 else 0.0
            eff = math.hypot(noise_sd, rep_sd)
            levels[m] = {"range": rng, "noise_sd": noise_sd, "repeat_sd": rep_sd, "eff_sd": eff,
                         "levels_4sd": rng / (4 * eff) if eff else float("nan"),
                         "levels_noise_only": rng / (4 * noise_sd) if noise_sd else float("nan")}
        out["A_levels"] = levels

    # Ngưỡng ngón cái: tư thế trỏ (cái gập) phải dưới, tư thế L (cái chĩa) phải trên
    def pct(v, q):
        v = sorted(v)
        return v[min(len(v) - 1, max(0, int(q * (len(v) - 1))))] if v else None
    tp = [num(r, "thumb_out") for r in hold_frames(rows, "A_point")]
    tl = [num(r, "thumb_out") for sid in ("A_small", "A_mid1", "A_max", "A_mid2", "A_mid3")
          for r in hold_frames(rows, sid)]
    if tp and tl:
        hi_point, lo_l = pct(tp, 0.95), pct(tl, 0.05)
        out["thumb_out"] = {"point_p95": hi_point, "l_pose_p05": lo_l, "separated": lo_l > hi_point,
                            "suggested": (hi_point + lo_l) / 2, "current": PinchSpeed.THUMB_OUT}

    # Phần B
    moves = {}
    for sid in ("B_depth", "B_tilt"):
        fr = hold_frames(rows, sid)
        if len(fr) < 10:
            continue
        palm = [num(r, "palm_px") for r in fr]
        moves[sid] = {"n": len(fr), "palm_px_max_over_min": max(palm) / min(palm),
                      **{m: {"mean": st.mean(v), "cv": sd(v) / st.mean(v)} for m in METRICS
                         if (v := [num(r, m) for r in fr])}}
    out["B_invariance"] = moves

    # Phần C
    vel_ref = []  # |da/dt| khi giữ yên (phần A), để đặt ngưỡng tốc độ nhận ra lúc thoát
    for sid in ("A_small", "A_mid1", "A_max", "A_mid2", "A_mid3"):
        vel_ref += speeds(hold_frames(rows, sid))
    if vel_ref:
        vel_ref.sort()
        out["hold_speed_p95"] = vel_ref[int(0.95 * (len(vel_ref) - 1))]
    rng = out.get("A_levels", {}).get("a_norm", {}).get("range")
    trials = [exit_trial(rows, s, rng) for s in steps if s["kind"] == "exit"]
    trials = [t for t in trials if t]
    out["C_trials"] = trials
    for method in {t["method"] for t in trials}:
        tt = [t for t in trials if t["method"] == method]
        lead = [t["lead_ms"] for t in tt if t["lead_ms"] is not None]
        out[f"C_{method}"] = {"n": len(tt),
                              "max_dev_median": st.median(t["max_dev"] for t in tt),
                              "max_dev_max": max(t["max_dev"] for t in tt),
                              "lead_ms_median": st.median(lead) if lead else None,
                              "lead_ms_max": max(lead) if lead else None,
                              "exit_speed_median": st.median(t["peak_speed"] for t in tt)}
    out["replay"] = replay(rows, steps)
    return out


def pts_of(r):
    if not int(r["hands"]) or not r.get("pts"):
        return None
    v = json.loads(r["pts"]) if isinstance(r["pts"], str) else r["pts"]
    return list(zip(v[0::2], v[1::2]))


def replay(rows, steps):
    """Chạy PinchSpeed trên từng bước đã ghi, như server làm với từng khung."""
    res = {"holds": {}, "exits": []}
    for s in steps:
        fr = [r for r in rows if r["step"] == s["id"]]
        if not fr or s["kind"] not in ("hold", "exit") or s["id"] in ("A_point", "A_closed"):
            if s["id"] == "A_point" and fr:  # tư thế trỏ thường: KHÔNG được vào chế độ
                ps = PinchSpeed()
                entered = False
                for r in fr:
                    ps.update(pts_of(r), float(r["t"]))
                    entered |= ps.active
                res["point_entered"] = entered
            continue
        ps, applied, t_prompt = PinchSpeed(), [], s.get("t_prompt")
        first_active = None
        for r in fr:
            v = ps.update(pts_of(r), float(r["t"]))
            if ps.active and first_active is None:
                first_active = float(r["t"]) - float(fr[0]["t"])
            if v is not None:
                applied.append((float(r["t"]), v))
        if s["kind"] == "hold":
            res["holds"][s["id"]] = {"entered": first_active is not None,
                                     "enter_s": round(first_active, 2) if first_active is not None else None,
                                     "applied": [v for _, v in applied]}
        else:
            before = [v for t, v in applied if t < t_prompt]
            after = [v for t, v in applied if t >= t_prompt]
            res["exits"].append({"id": s["id"], "method": s["method"], "speed_at_prompt": before[-1] if before else None,
                                 "changed_after_prompt": after, "ok": bool(before) and not after})
    return res


def speeds(fr, dt_min=0.08):
    """|da/dt| (a_norm mỗi giây), lấy hiệu so với khung cách đó ít nhất dt_min giây cho đỡ nhiễu."""
    out, j = [], 0
    for i in range(len(fr)):
        while j < i and float(fr[i]["t"]) - float(fr[j + 1]["t"]) >= dt_min:
            j += 1
        dt = float(fr[i]["t"]) - float(fr[j]["t"])
        if dt >= dt_min and dt < 0.3:
            out.append(abs(num(fr[i], "a_norm") - num(fr[j], "a_norm")) / dt)
    return out


def exit_trial(rows, s, rng):
    fr = [r for r in rows if r["step"] == s["id"]]
    tp = s["t_prompt"]
    pre = [r for r in fr if tp - 0.5 <= float(r["t"]) < tp and int(r["hands"]) and int(r["pose_ok"])]
    post = [r for r in fr if float(r["t"]) >= tp]
    if len(pre) < 5 or not post:
        return None
    v0 = st.mean(num(r, "a_norm") for r in pre)
    s0 = max(sd([num(r, "a_norm") for r in pre]), 0.01)
    # hệ thống nhận ra thoát: mất tay, hoặc tư thế sai DEBOUNCE khung liền (khung đầu của chuỗi = lúc tư thế bắt đầu đổi)
    t_exit, bad = None, 0
    for r in post:
        bad = bad + 1 if not int(r["hands"]) or not int(r["pose_ok"]) else 0
        if bad == 1 and not int(r["hands"]):
            t_exit = float(r["t"])  # mất tay: biết ngay (cursor.py còn giữ con trỏ lost_grace, nhưng không nhận giá trị mới)
            break
        if bad >= DEBOUNCE:
            t_exit = float(r["t"])
            break
    seen = [r for r in post if (t_exit is None or float(r["t"]) < t_exit) and int(r["hands"]) and int(r["pose_ok"])]
    devs = [(float(r["t"]), num(r, "a_norm") - v0) for r in seen]
    thr = max(3 * s0, 0.05 * rng) if rng else 3 * s0
    t_dev = next((t for t, d in devs if abs(d) > thr), None)
    max_dev = max((abs(d) for _, d in devs), default=0.0)
    return {"id": s["id"], "method": s["method"], "v0": round(v0, 3), "sd0": round(s0, 4),
            "max_dev": round(max_dev, 3), "max_dev_share_of_range": round(max_dev / rng, 3) if rng else None,
            "reaction_ms": round(1000 * (t_dev - tp)) if t_dev else None,
            "lead_ms": round(1000 * (t_exit - t_dev)) if t_dev and t_exit else None,
            "exit_detected_ms": round(1000 * (t_exit - tp)) if t_exit else None,
            "peak_speed": round(max(speeds(seen), default=0.0), 2)}


def report(s):
    say("\n===== KẾT QUẢ =====")
    say(f"Khung hình: {s['frames']}, {s.get('fps', '?')} fps")
    if "A_levels" in s:
        say("\nPhần A - nhiễu và số nấc (độ lệch chuẩn hiệu dụng = nhiễu khi giữ yên + độ lặp lại giữa 3 lần 'vừa'):")
        say(f"  {'cách đo':8} {'dải':>8} {'nhiễu sd':>9} {'lặp lại sd':>11} {'số nấc':>7} {'(chỉ nhiễu)':>12}")
        for m, v in s["A_levels"].items():
            say(f"  {m:8} {v['range']:8.3f} {v['noise_sd']:9.4f} {v['repeat_sd']:11.4f} {v['levels_4sd']:7.1f} "
                f"{v['levels_noise_only']:12.1f}")
    for sid, h in s.get("A_holds", {}).items():
        if h.get("pose_ok_share", 1) < 0.9:
            say(f"  chú ý: {sid} chỉ {100 * h['pose_ok_share']:.0f}% khung đúng tư thế L")
    if "thumb_out" in s:
        v = s["thumb_out"]
        say(f"\nNgón cái (đầu cái - gốc trỏ / cỡ bàn tay): tư thế trỏ p95 {v['point_p95']:.2f}, tư thế L p5 {v['l_pose_p05']:.2f}"
            f" -> {'tách được' if v['separated'] else 'CHỒNG NHAU'}, ngưỡng gợi ý {v['suggested']:.2f} (đang dùng {v['current']})")
    if s.get("B_invariance"):
        say("\nPhần B - hệ số biến thiên khi di tay (nhỏ hơn = ít bị ảnh hưởng hơn):")
        for sid, v in s["B_invariance"].items():
            cvs = "  ".join(f"{m} {100 * v[m]['cv']:.1f}%" for m in METRICS if m in v)
            say(f"  {sid}: {cvs}   (cỡ bàn tay trên ảnh đổi {v['palm_px_max_over_min']:.2f} lần)")
    if s.get("C_trials"):
        say("\nPhần C - lúc thoát (a_norm; lead = độ mở đã trôi sớm bao lâu trước khi hệ thống nhận ra thoát):")
        for t in s["C_trials"]:
            say(f"  {t['id']}: trôi tối đa {t['max_dev']:.3f} ({t['max_dev_share_of_range']}) | "
                f"lead {t['lead_ms']} ms | nhận ra sau {t['exit_detected_ms']} ms | tốc độ đỉnh {t['peak_speed']}/s")
        for k in ("C_rut", "C_ha"):
            if k in s:
                v = s[k]
                say(f"  {k}: {v['n']} lần, trôi trung vị {v['max_dev_median']:.3f} (lớn nhất {v['max_dev_max']:.3f}), "
                    f"lead trung vị {v['lead_ms_median']} ms (lớn nhất {v['lead_ms_max']} ms)")
        if "hold_speed_p95" in s:
            say(f"  tốc độ đổi độ mở khi giữ yên, phân vị 95: {s['hold_speed_p95']:.2f}/s")
    rp = s.get("replay", {})
    if rp:
        say("\nPhát lại PinchSpeed (logic server dùng khi PINCH_SPEED=1):")
        if "point_entered" in rp:
            say(f"  tư thế trỏ thường vào nhầm chế độ chỉnh tốc độ: {'CÓ' if rp['point_entered'] else 'không'}")
        for sid, h in rp["holds"].items():
            say(f"  {sid}: {'vào chế độ sau ' + str(h['enter_s']) + ' s' if h['entered'] else 'KHÔNG vào được chế độ'}"
                f", áp dụng {h['applied']}" + ("  <- nhảy nấc khi giữ yên" if len(h["applied"]) > 1 else ""))
        ex = rp["exits"]
        if ex:
            for e in ex:
                say(f"  {e['id']}: tốc độ lúc nhắc thoát {e['speed_at_prompt']}, đổi sau đó {e['changed_after_prompt']}"
                    f" -> {'ĐÚNG' if e['ok'] else 'SAI'}")
            say(f"  lúc thoát giữ đúng tốc độ: {sum(e['ok'] for e in ex)}/{len(ex)} lần")


def save(folder, rows, steps, summary):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "frames.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
    (folder / "steps.json").write_text(json.dumps(steps, ensure_ascii=False, indent=1))
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))


def load(folder):
    with open(folder / "frames.csv") as fh:
        rows = list(csv.DictReader(fh))
    return rows, json.loads((folder / "steps.json").read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="thuc")
    ap.add_argument("--parts", default="A,B,C", help="phần cần đo, ví dụ A,C")
    ap.add_argument("--exit-trials", type=int, default=6, help="số lần thoát ở phần C (luân phiên rút tay / hạ tay)")
    ap.add_argument("--no-window", action="store_true", help="không mở cửa sổ camera, chỉ in lời nhắc ra terminal")
    ap.add_argument("--analyze", type=Path, help="chỉ phân tích lại một thư mục đã ghi")
    args = ap.parse_args()

    if args.analyze:
        rows, steps = load(args.analyze)
        summary = analyze(rows, steps)
        report(summary)
        (args.analyze / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
        return

    parts = {p.strip().upper() for p in args.parts.split(",")}
    rig = Rig(window=not args.no_window)
    rows, steps = [], []
    say("Camera mở. Một bàn tay trong khung, tư thế L: duỗi ngón cái và ngón trỏ, gập ba ngón còn lại.")
    try:
        if "A" in parts:
            say("\n=== PHẦN A: nhiễu và số nấc ===")
            for sid, kind, text, secs in STEPS_A:
                if rig.stop:
                    break
                steps.append(run_timed(rig, rows, sid, kind, text, secs))
        if "B" in parts:
            say("\n=== PHẦN B: độ bất biến khi di tay ===")
            for sid, kind, text, secs in STEPS_B:
                if rig.stop:
                    break
                steps.append(run_timed(rig, rows, sid, kind, text, secs))
        if "C" in parts:
            say("\n=== PHẦN C: biến dạng lúc thoát ===")
            for n in range(1, args.exit_trials + 1):
                if rig.stop:
                    break
                method, how = EXIT_METHODS[(n - 1) % len(EXIT_METHODS)]
                s = run_exit(rig, rows, n, method, how)
                if s:
                    steps.append(s)
    except KeyboardInterrupt:
        say("\nDừng sớm, tổng kết phần đã đo.")
    finally:
        rig.close()

    summary = analyze(rows, steps)
    report(summary)
    folder = ROOT / "logs" / time.strftime(f"pinch_eval_{args.label}_%Y%m%d_%H%M%S")
    save(folder, rows, steps, summary)
    say(f"\nĐã lưu {folder}")


if __name__ == "__main__":
    main()
