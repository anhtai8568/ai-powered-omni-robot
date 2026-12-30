"""
THỬ NGHIỆM: chỉnh tốc độ bằng độ mở ngón cái - ngón trỏ của tay thuận (bật bằng PINCH_SPEED=1 khi chạy server).

Tư thế L: duỗi ngón trỏ, chĩa ngón cái ra, gập ba ngón còn lại. Giữ tư thế này vài khung thì vào chế độ chỉnh
tốc độ; mở rộng hai ngón = nhanh hơn, khép lại = chậm hơn, theo các nấc 10 %.

Vấn đề cần tránh: lúc bỏ tay ra (rút tay, khép ngón, nắm tay) độ mở cũng đổi, nên nếu lấy giá trị lúc thoát thì
tốc độ bị trượt theo. Cách làm ở đây: một nấc chỉ được ÁP DỤNG khi đã đứng yên ARM_S giây. Động tác thoát diễn ra
nhanh hơn thế (đo bằng tests/pinch_aperture_eval.py, phần C), nên các nấc đi qua lúc thoát không bao giờ được áp
dụng, và tốc độ giữ đúng nấc người dùng đã dừng lại. Không cần cử chỉ "khóa" riêng.

Độ mở chuẩn hóa: a = |đầu cái - đầu trỏ| / |cổ tay - gốc ngón giữa| (chia cho cỡ bàn tay trên ảnh, nên không đổi
khi đưa tay lại gần hay ra xa camera). Các ngưỡng dưới đây là giá trị ban đầu, sẽ chỉnh theo số đo trên tay thật.
"""
import math

from ai.hands import WRIST, MIDDLE_MCP, INDEX_MCP, INDEX_TIP, extended_fingers

THUMB_TIP = 4


def aperture(pts):
    """Độ mở chuẩn hóa a và độ chĩa của ngón cái (đầu cái - gốc trỏ), cùng chia cho cỡ bàn tay."""
    palm = math.dist(pts[WRIST], pts[MIDDLE_MCP]) or 1e-6
    return math.dist(pts[THUMB_TIP], pts[INDEX_TIP]) / palm, math.dist(pts[THUMB_TIP], pts[INDEX_MCP]) / palm


class PinchSpeed:
    LEVELS = tuple(range(10, 101, 10))  # phần trăm tốc độ tối đa
    A_LO, A_HI = 0.30, 1.30   # a <= A_LO -> nấc thấp nhất, a >= A_HI -> nấc cao nhất (không cần khép hẳn / mở hết cỡ)
    HYST = 0.3                # phải vượt quá biên giữa hai nấc thêm chừng này (tính theo bề rộng một nấc) mới đổi nấc
    THUMB_OUT = 0.75          # độ chĩa ngón cái tối thiểu để VÀO chế độ (phân biệt với tư thế trỏ, cái gập)
    ENTER_FRAMES = 5          # số khung liền ở tư thế L để vào chế độ
    EXIT_FRAMES = 3           # số khung liền sai tư thế để ra khỏi chế độ (như Cursor.debounce)
    ARM_S = 0.5               # nấc phải đứng yên chừng này mới được áp dụng

    def __init__(self):
        self.reset()

    def reset(self):
        self.active = False
        self.level = None       # chỉ số nấc đang chỉ (chưa chắc được áp dụng)
        self.applied = None     # chỉ số nấc đã áp dụng gần nhất trong lần vào chế độ này
        self.a = 0.0
        self._since = 0.0       # lúc nấc hiện tại bắt đầu
        self._enter = 0
        self._bad = 0
        self._t = 0.0

    def _position(self, a):
        n = len(self.LEVELS) - 1
        return min(n, max(0.0, (a - self.A_LO) / (self.A_HI - self.A_LO) * n))

    def update(self, pts, t):
        """pts: 21 điểm tay thuận (hoặc None), t: giây. Trả về phần trăm tốc độ MỚI khi vừa áp dụng một nấc,
        ngược lại None."""
        self._t = t
        if pts is None:  # mất tay: thoát ngay; nấc đang chỉ dở chưa đủ ARM_S thì bỏ
            self.reset()
            return None
        ext = extended_fingers(pts)
        a, thumb = aperture(pts)
        self.a = a
        if not self.active:
            self._enter = self._enter + 1 if ext == {"index"} and thumb >= self.THUMB_OUT else 0
            if self._enter < self.ENTER_FRAMES:
                return None
            self.active, self._bad = True, 0
            self.level, self._since = round(self._position(a)), t
            return None
        if ext != {"index"}:  # gập ngón trỏ (nắm tay, khép hẳn) hoặc duỗi thêm ngón khác
            self._bad += 1
            if self._bad >= self.EXIT_FRAMES:
                self.reset()
            return None
        self._bad = 0
        p = self._position(a)
        if abs(p - self.level) > 0.5 + self.HYST:
            self.level, self._since = round(p), t
        if self.level != self.applied and t - self._since >= self.ARM_S:
            self.applied = self.level
            return self.LEVELS[self.level]
        return None

    def state(self):
        """Cho dashboard / hình vẽ: đang ở chế độ không, nấc đang chỉ, tiến độ chờ áp dụng (0..1)."""
        if not self.active:
            return {"active": False}
        armed = self.level == self.applied
        return {"active": True, "pct": self.LEVELS[self.level], "a": round(self.a, 3),
                "progress": 1.0 if armed else round(min(1.0, (self._t - self._since) / self.ARM_S), 2)}
