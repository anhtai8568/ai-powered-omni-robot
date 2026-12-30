"""
Kiểm tra logic tay bằng bàn tay giả (21 điểm dựng bằng toán, không cần camera):
phân loại cử chỉ lái, gán vai trò hai tay, con trỏ (tư thế, lọc mượt, chống lệch khi click).

    python tests/test_hands_logic.py
"""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ai.drive.gestures import classify  # noqa: E402
from ai.hands import FINGERS, Hand, RoleAssigner, split_roles  # noqa: E402
from ai.ui.cursor import Cursor, OneEuro, ui_pose  # noqa: E402

W, H = 640, 480
FINGER_DIR = {"index": -0.15, "middle": 0.0, "ring": 0.15, "pinky": 0.3}  # lệch góc quạt các ngón


def make_hand(extended, wrist=(320, 400), tip_dx=0.0, tip_dy=0.0, point_angle=90.0):
    """Bàn tay giả: cổ tay ở `wrist`, các ngón trong `extended` duỗi theo hướng point_angle (độ, 90 = lên),
    ngón còn lại gập. Đầu ngón trỏ dịch thêm (tip_dx, tip_dy) pixel."""
    pts = [wrist] * 21
    base = math.radians(point_angle)
    for name, (tip, pip) in FINGERS.items():
        a = base + FINGER_DIR[name]
        ux, uy = math.cos(a), -math.sin(a)
        mcp = tip - 3
        pts[mcp] = (wrist[0] + ux * 60, wrist[1] + uy * 60)
        pts[pip] = (wrist[0] + ux * 100, wrist[1] + uy * 100)
        far = 160 if name in extended else 70   # duỗi: đầu ngón xa cổ tay hơn khớp giữa; gập: gần hơn
        pts[tip] = (wrist[0] + ux * far, wrist[1] + uy * far)
    pts[8] = (pts[8][0] + tip_dx, pts[8][1] + tip_dy)
    return pts


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        check.failed += 1


check.failed = 0

# ---- 1. Cử chỉ lái (bản 1) vẫn đúng sau khi tách thư mục ----
check("nắm tay -> fist", classify(make_hand(set())) == "fist")
check("xòe tay -> palm", classify(make_hand(set(FINGERS))) == "palm")
for ang, want in ((90, "point_up"), (0, "point_right"), (180, "point_left"), (270, "point_down"),
                  (45, "point_up_right"), (135, "point_up_left")):
    check(f"chỉ {ang} độ -> {want}", classify(make_hand({"index"}, point_angle=ang)) == want)
check("chữ V sang phải -> v_right", classify(make_hand({"index", "middle"}, point_angle=0)) == "v_right")
check("không có tay -> None", classify(None) is None)

# ---- 2. Tư thế của tay giao diện ----
check("trỏ -> point", ui_pose(make_hand({"index"})) == "point")
check("trỏ + giữa -> click", ui_pose(make_hand({"index", "middle"})) == "click")
check("xòe -> idle", ui_pose(make_hand(set(FINGERS))) == "idle")
check("nắm -> idle", ui_pose(make_hand(set())) == "idle")
check("trỏ + giữa + áp út -> idle", ui_pose(make_hand({"index", "middle", "ring"})) == "idle")

# ---- 3. Vai trò hai tay ----
ra = RoleAssigner()
left_on_screen, right_on_screen = make_hand({"index"}, wrist=(180, 400)), make_hand({"index"}, wrist=(460, 400))
hands = ra.assign([Hand(right_on_screen, "Left"), Hand(left_on_screen, "Left")])  # nhãn MediaPipe cố tình sai
check("2 tay: tay bên trái ảnh = left, bên phải = right (bỏ qua nhãn sai)",
      {h.side for h in hands} == {"left", "right"} and min(hands, key=lambda h: h.pts[0][0]).side == "left")
ui, drive = split_roles(hands, "right")
check("tay thuận phải -> giao diện là tay bên phải ảnh", ui.pts[0][0] > 320 and drive.pts[0][0] < 320)
ui, drive = split_roles(hands, "left")
check("đổi tay thuận trái -> hai vai trò đổi chỗ", ui.pts[0][0] < 320 and drive.pts[0][0] > 320)
only_right = ra.assign([Hand(make_hand({"index"}, wrist=(465, 400)), "Right")])  # nhãn "ngược", nhưng ở gần tay phải vừa thấy
check("2 tay -> còn 1 tay ở gần chỗ cũ: giữ vai trò theo vị trí, không theo nhãn", only_right[0].side == "right")
fresh = RoleAssigner().assign([Hand(make_hand({"index"}), "Left")])
check('1 tay, chưa có lịch sử: nhãn MediaPipe "Left" nghĩa là tay PHẢI (ảnh đã lật)', fresh[0].side == "right")
fresh = RoleAssigner().assign([Hand(make_hand({"index"}), "Right")])
check('1 tay, nhãn MediaPipe "Right" nghĩa là tay TRÁI', fresh[0].side == "left")

# đo trên máy thật: chỉ giơ tay phải thì MediaPipe gắn nhãn "Left" 251/253 khung, 2 khung đầu gắn nhãn "Right"
rb = RoleAssigner()
seq = ["Right", "Right"] + ["Left"] * 30
sides = [rb.assign([Hand(make_hand({"index"}, wrist=(460, 400)), lab)])[0].side for lab in seq]
check("nhãn nhầm ở 2 khung đầu: cuối cùng vẫn đúng là tay phải", sides[-1] == "right")
check("nhãn nhầm thoáng qua giữa chừng không đổi vai", all(s == "right" for s in sides[4:]))
rb = RoleAssigner()
seq = ["Left"] * 20 + ["Right"] * 2 + ["Left"] * 10
sides = [rb.assign([Hand(make_hand({"index"}, wrist=(460, 400)), lab)])[0].side for lab in seq]
check("tay phải đang ổn định, 2 khung nhãn sai: không bị đổi sang tay lái", all(s == "right" for s in sides))
rb = RoleAssigner()
rb.assign([])
sides = [rb.assign([Hand(make_hand({"index"}, wrist=(180, 400)), "Right")])[0].side for _ in range(5)]
check("tay trái (nhãn Right) xuất hiện riêng: vai tay trái", all(s == "left" for s in sides))
# hạ tay rồi giơ tay kia vào đúng chỗ cũ: không được kế thừa vai cũ
rb = RoleAssigner()
for _ in range(15): rb.assign([Hand(make_hand({"index"}, wrist=(460, 400)), "Left")])
rb.assign([])
sides = [rb.assign([Hand(make_hand({"index"}, wrist=(460, 400)), "Right")])[0].side for _ in range(5)]
check("hạ tay phải, giơ tay trái vào cùng chỗ: nhận là tay trái", sides[-1] == "left")

# tự hiệu chỉnh: hai tay nhưng nhãn khớp vị trí kiểu KHÔNG đổi (Left bên trái ảnh) liên tục -> đổi quy ước
rc = RoleAssigner()
for _ in range(60):
    rc.assign([Hand(make_hand({"index"}, wrist=(180, 400)), "Left"), Hand(make_hand({"index"}, wrist=(460, 400)), "Right")])
check("nhãn mâu thuẫn quy ước hiện tại nhiều lần: tự đổi quy ước", rc.flipped is False)
rc.assign([])
check("sau khi tự đổi: 1 tay nhãn Left -> tay trái", rc.assign([Hand(make_hand({"index"}, wrist=(180, 400)), "Left")])[0].side == "left")
rd = RoleAssigner()
for _ in range(60):
    rd.assign([Hand(make_hand({"index"}, wrist=(180, 400)), "Right"), Hand(make_hand({"index"}, wrist=(460, 400)), "Left")])
check("nhãn khớp quy ước hiện tại: giữ nguyên quy ước", rd.flipped is True)

# Chế độ Thủ công: không có tay lái, tay nào đang thấy cũng là tay giao diện
only_one = [Hand(make_hand({"index"}, wrist=(180, 400)), "Right", side="left")]   # chỉ tay trái, kể cả khi bị đoán là tay lái
ui, drive = split_roles(only_one, "right", drive_active=True)
check("Cử chỉ: chỉ tay trái -> là tay lái, không có tay giao diện", ui is None and drive is only_one[0])
ui, drive = split_roles(only_one, "right", drive_active=False)
check("Thủ công: chỉ một tay (dù bị đoán là tay lái) -> là tay giao diện", ui is only_one[0] and drive is None)
both = [Hand(make_hand({"index"}, wrist=(180, 400)), "Right", side="left"), Hand(make_hand({"index"}, wrist=(460, 400)), "Left", side="right")]
ui, drive = split_roles(both, "right", drive_active=False)
check("Thủ công: có cả hai tay -> tay thuận làm giao diện, không có tay lái", ui.side == "right" and drive is None)
ui, drive = split_roles([], "right", drive_active=False)
check("Thủ công: không thấy tay -> không có gì", ui is None and drive is None)

# ---- 4. Con trỏ ----
random.seed(1)


def run(cursor, frames, t0=0.0, fps=30):
    out = []
    for i, pts in enumerate(frames):
        out.append(cursor.update(pts, W, H, t0 + i / fps))
    return out


c = Cursor(region=0.65)
out = run(c, [make_hand({"index"}) for _ in range(10)])
check("tay trỏ xuất hiện: sau 3 khung tư thế là point", out[1]["pose"] == "none" and out[3]["pose"] == "point")
check("không thấy tay: sau thời gian ân hạn thì none",
      run(c, [None] * 12, t0=1.0)[-1]["pose"] == "none")

# lọc mượt: tay đứng yên + nhiễu 2 px -> con trỏ rung ít hơn nhiều so với không lọc
c = Cursor(region=0.65)
raw_xs, out_xs = [], []
for i in range(90):
    jx, jy = random.gauss(0, 2), random.gauss(0, 2)
    o = c.update(make_hand({"index"}, tip_dx=jx, tip_dy=jy), W, H, i / 30)
    if i > 30:
        out_xs.append(o["x"])
        raw_xs.append(0.5 + (320 + jx - 320) / W / 0.65)  # vị trí không lọc (chuẩn hóa, cùng cách ánh xạ)
sd = lambda v: math.sqrt(sum((a - sum(v) / len(v)) ** 2 for a in v) / len(v))
check(f"lọc mượt: độ rung giảm (không lọc {sd(raw_xs):.4f} -> có lọc {sd(out_xs):.4f})", sd(out_xs) < 0.6 * sd(raw_xs))

# tay di nhanh: không trễ quá nhiều
c = Cursor(region=0.65)
xs = []
for i in range(60):
    o = c.update(make_hand({"index"}, tip_dx=min(i, 30) * 4), W, H, i / 30)  # tay đi 120 px trong 1 s rồi dừng (vẫn ở giữa khung)
    xs.append(o["x"])
target = (Cursor._stretch(make_hand({"index"}, tip_dx=120)[8][0] / W) - 0.5) / 0.65 + 0.5
check(f"tay đi nhanh rồi dừng: sau 0.2 s con trỏ cách đích {abs(xs[36] - target) * W * 0.65:.1f} px", abs(xs[36] - target) * W * 0.65 < 3)

# mặc định (region 1.0): con trỏ trùng đúng đầu ngón trỏ trong khung camera
c = Cursor()
for i in range(40):
    o = c.update(make_hand({"index"}, tip_dx=60, tip_dy=-40), W, H, i / 30)
tip = make_hand({"index"}, tip_dx=60, tip_dy=-40)[8]
check(f"con trỏ trùng đầu ngón trỏ: lệch {abs(o['x'] - tip[0] / W) * W:.2f} px ngang, {abs(o['y'] - tip[1] / H) * H:.2f} px dọc",
      abs(o["x"] - tip[0] / W) * W < 1 and abs(o["y"] - tip[1] / H) * H < 1)
check("chỉ trỏ: điểm tác động trùng con trỏ", o["ax"] == o["x"] and o["ay"] == o["y"])

# chống lệch khi click: duỗi ngón giữa làm đầu ngón trỏ xê dịch 25 px -> ĐIỂM TÁC ĐỘNG không được nhảy,
# còn con trỏ hiển thị vẫn bám đầu ngón tay
c = Cursor(region=0.65)
frames = [make_hand({"index"}) for _ in range(30)]                                        # trỏ yên 1 s
frames += [make_hand({"index", "middle"}, tip_dx=25, tip_dy=-15) for _ in range(15)]      # duỗi giữa: đầu trỏ xê dịch
out = run(c, frames)
before = out[29]
during = out[-1]
shift = math.hypot(during["ax"] - before["ax"], during["ay"] - before["ay"])
shown = math.hypot(during["x"] - before["x"], during["y"] - before["y"])
unfixed = math.hypot(25 / W / 0.65, 15 / H / 0.65)
check("duỗi ngón giữa: tư thế -> click", during["pose"] == "click")
check(f"chống lệch: điểm tác động lệch {shift:.4f} (không chống: {unfixed:.4f})", shift < 0.25 * unfixed)
check(f"con trỏ hiển thị vẫn bám đầu ngón tay: dịch {shown:.4f} (đầu ngón dịch {unfixed:.4f})", abs(shown - unfixed) < 0.1 * unfixed)

# kéo: trong lúc click, tay di 60 px thì con trỏ đi theo
frames2 = [make_hand({"index", "middle"}, tip_dx=25 + i * 4, tip_dy=-15) for i in range(15)]
out2 = run(c, frames2, t0=1.0)
moved = out2[-1]["ax"] - during["ax"]
check(f"kéo khi click: tay đi 56 px, điểm tác động đi {moved * W * 0.65:.0f} px", 40 < moved * W * 0.65 < 70)

# nhả click: con trỏ không giật
frames3 = [make_hand({"index"}, tip_dx=25 + 56, tip_dy=0) for _ in range(20)]
out3 = run(c, frames3, t0=2.0)
step = max(abs(b["ax"] - a["ax"]) for a, b in zip(out3, out3[1:]))
check(f"nhả click: điểm tác động không nhảy (bước lớn nhất {step:.4f})", step < 0.03)

# tư thế thoáng qua (1 khung) không làm đổi tư thế
c = Cursor(region=0.65)
frames = [make_hand({"index"}) for _ in range(10)] + [make_hand({"index", "middle"})] + [make_hand({"index"}) for _ in range(5)]
out = run(c, frames)
check("1 khung 'click' thoáng qua không làm bấm nhầm", all(o["pose"] != "click" for o in out))

# OneEuro cơ bản
f = OneEuro()
check("OneEuro: giá trị đầu giữ nguyên", f(0.3, 0.0) == 0.3)

# ---- Gần mép khung: con trỏ chạy nhanh hơn ngón tay, và giữ lại khi tay mất ngay ở mép ----
S = Cursor._stretch
check("kéo giãn: ở giữa khung giữ nguyên (trùng đầu ngón)", all(S(f) == f for f in (0.4, 0.45, 0.5, 0.55, 0.6)))
check("kéo giãn: đầu ngón cách mép 8% khung thì con trỏ chạm mép",
      abs(S(1 - Cursor.EDGE_MARGIN) - 1.0) < 1e-9 and abs(S(Cursor.EDGE_MARGIN) - 0.0) < 1e-9)
fs = [i / 200 for i in range(201)]
check("kéo giãn: đơn điệu, đối xứng, liên tục", all(S(a) <= S(b) for a, b in zip(fs, fs[1:]))
      and all(abs(S(f) + S(1 - f) - 1) < 1e-9 for f in fs)
      and abs(S(0.8 + 1e-9) - S(0.8)) < 1e-6)
base = make_hand({"index"})[8][0]
c = Cursor()
o = run(c, [make_hand({"index"}, tip_dx=(1 - Cursor.EDGE_MARGIN) * W - base) for _ in range(30)])[-1]
check(f"đầu ngón cách mép phải 6% khung: con trỏ x = {o['x']:.3f} (chạm mép)", o["x"] > 0.995)
check("thanh trượt ở góc màn hình với tới được mà tay không ra khỏi khung", o["x"] > 0.995 and (1 - Cursor.EDGE_MARGIN) * W < W)

# đi vào dải kéo giãn: độ trễ bộ lọc nhân theo hệ số kéo giãn nên ngưỡng rộng hơn vùng giữa
c = Cursor(region=0.65)
xs = []
for i in range(60):
    xs.append(c.update(make_hand({"index"}, tip_dx=min(i, 30) * 6), W, H, i / 30)["x"])
target = (Cursor._stretch(make_hand({"index"}, tip_dx=180)[8][0] / W) - 0.5) / 0.65 + 0.5
check(f"tay đi nhanh vào dải gần mép rồi dừng: sau 0.2 s con trỏ cách đích {abs(xs[36] - target) * W * 0.65:.1f} px",
      abs(xs[36] - target) * W * 0.65 < 14)

edge_hand = lambda: make_hand({"index"}, tip_dx=0.95 * W - base)
c = Cursor()
run(c, [edge_hand() for _ in range(15)])
s_edge = c.update(None, W, H, 15 / 30 + 0.7)  # 0.7 s sau khi mất tay sát mép
check("mất tay sát mép khung: giữ con trỏ và tư thế 0.7 s", s_edge["pose"] == "point" and s_edge["x"] > 0.99)
s_gone = c.update(None, W, H, 15 / 30 + 1.2)
check("mất tay sát mép quá 1 s thì ẩn con trỏ", s_gone["pose"] == "none")
c = Cursor()
run(c, [make_hand({"index"}) for _ in range(15)])
check("mất tay ở giữa khung: chỉ ân hạn 0.3 s như cũ", c.update(None, W, H, 15 / 30 + 0.7)["pose"] == "none")

# ---- Thử nghiệm: chỉnh tốc độ bằng độ mở ngón cái - ngón trỏ (ai/ui/pinch_speed.py) ----
from ai.ui.pinch_speed import PinchSpeed, aperture  # noqa: E402


def make_l(a, scale=1.0, extended=frozenset({"index"}), thumb_out=True):
    """Tư thế L: ngón trỏ duỗi lên, đầu ngón cái nằm ngang cách đầu ngón trỏ a lần cỡ bàn tay (cổ tay - gốc giữa).
    thumb_out=False: ngón cái gập sát gốc ngón trỏ (tư thế trỏ bình thường). scale: phóng quanh cổ tay (tay gần camera)."""
    pts = make_hand(set(extended))
    palm = math.dist(pts[0], pts[9])
    pts[4] = (pts[8][0] - a * palm, pts[8][1]) if thumb_out else (pts[5][0] - 5, pts[5][1] + 5)
    wx, wy = pts[0]
    return [(wx + (x - wx) * scale, wy + (y - wy) * scale) for x, y in pts]


def feed(ps, frames, t0, fps=30):
    """Đưa lần lượt các khung vào PinchSpeed, trả về (các tốc độ được áp dụng, thời điểm kế tiếp)."""
    out = []
    for i, pts in enumerate(frames):
        v = ps.update(pts, t0 + i / fps)
        if v is not None:
            out.append(v)
    return out, t0 + len(frames) / fps


check("độ mở chuẩn hóa không đổi khi tay lại gần camera gấp đôi",
      abs(aperture(make_l(1.0))[0] - aperture(make_l(1.0, scale=2.0))[0]) < 1e-9)
ps = PinchSpeed()
got, t = feed(ps, [make_l(1.0, thumb_out=False) for _ in range(30)], 0.0)
check("tư thế trỏ (ngón cái gập) không vào chế độ chỉnh tốc độ", not ps.active and got == [])
ps = PinchSpeed()
got, t = feed(ps, [make_l(1.0) for _ in range(4)], 0.0)
check("tư thế L mới 4 khung: chưa vào chế độ", not ps.active)
got, t = feed(ps, [make_l(1.0) for _ in range(10)], t)
check("tư thế L 14 khung: đã vào chế độ, nấc 70% chưa áp dụng (chưa đứng yên 0.5 s)", ps.active and got == [])
got, t = feed(ps, [make_l(1.0) for _ in range(15)], t)
check(f"giữ yên đủ 0.5 s: áp dụng 70% đúng một lần (được {got})", got == [70])
got, t = feed(ps, [make_l(1.0) for _ in range(30)], t)
check("giữ yên tiếp: không gửi lại", got == [])
# khép nhanh trong 0.2 s rồi rút tay: các nấc đi qua không được áp dụng
got, t = feed(ps, [make_l(1.0 - 0.7 * (i + 1) / 6) for i in range(6)] + [None] * 5, t)
check(f"khép nhanh rồi rút tay: tốc độ giữ 70% (không áp dụng nấc nào, được {got})", got == [] and not ps.active)
ps = PinchSpeed()
got, t = feed(ps, [make_l(1.0) for _ in range(25)], 0.0)
got, t = feed(ps, [make_l(1.0, extended=frozenset()) for _ in range(5)], t)
check("nắm tay (gập ngón trỏ) 3 khung: thoát chế độ, không đổi tốc độ", not ps.active and got == [])
ps = PinchSpeed()
got, t = feed(ps, [make_l(1.0) for _ in range(25)], 0.0)
got, t = feed(ps, [make_l(1.0, extended=frozenset({"index", "middle"})) for _ in range(5)], t)
check("duỗi thêm ngón giữa: thoát chế độ", not ps.active and got == [])
# biên giữa nấc 6 (70%) và 7 (80%) là p = 6.5 <=> a = 0.3 + 6.5/9 = 1.022; rung quanh biên không làm nhảy nấc
ps = PinchSpeed()
rng = random.Random(3)
got, t = feed(ps, [make_l(1.0) for _ in range(25)], 0.0)
got, t = feed(ps, [make_l(1.022 + rng.uniform(-0.02, 0.02)) for _ in range(60)], t)
check(f"rung quanh biên hai nấc (+-0.02): giữ 70% (được {got})", got == [] and ps.state()["pct"] == 70)
got, t = feed(ps, [make_l(0.5) for _ in range(20)], t)
check(f"chủ ý khép về a = 0.5 rồi giữ 0.5 s: áp dụng 30% (được {got})", got == [30])
got, t = feed(ps, [make_l(2.0) for _ in range(20)], t)
check(f"mở quá cỡ: kẹp ở 100% (được {got})", got == [100])
got, t = feed(ps, [make_l(0.0) for _ in range(20)], t)
check(f"khép sát (ngón trỏ vẫn duỗi): kẹp ở 10% (được {got})", got == [10])
check("state() khi đang chỉnh: có nấc và tiến độ", ps.state()["active"] and ps.state()["progress"] == 1.0)

print(f"\n{'TẤT CẢ ĐỀU ĐẠT' if check.failed == 0 else str(check.failed) + ' BÀI KHÔNG ĐẠT'}")
sys.exit(1 if check.failed else 0)
