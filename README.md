# AI-Powered Omni Robot

**Đề tài:** *A Touch-Free Bimanual Gesture Interface for Simultaneous GUI Control and Teleoperation of an Omnidirectional Robot*
(cùng tên với bài nghiên cứu; "AI-Powered Omni Robot" là tên ngắn của project).

Robot omni 4 bánh (bánh chéo 45°) vận hành **hoàn toàn không chạm** bằng hai bàn tay trước một webcam laptop:
**tay thuận** điều khiển giao diện web (con trỏ, click, kéo thanh trượt, dừng khẩn cấp), **tay không thuận** lái robot.
Hướng ứng dụng: vận hành robot trong bệnh viện, phòng thí nghiệm, phòng sạch, nơi người vận hành đeo găng hoặc phải giữ
tay vô trùng nên không nên chạm chuột, bàn phím.

```
Webcam -> MediaPipe (21 điểm mỗi bàn tay) -> phân vai hai tay -> tay thuận: con trỏ trên dashboard
                                                               -> tay không thuận: cử chỉ lái
       -> vòng điều khiển 20 Hz (giới hạn gia tốc) -> UDP qua WiFi do ESP32 phát
       -> ESP32: động học omni + feedforward/PI cho từng bánh, 100 Hz (encoder 8112 xung/vòng)
```

- Lái 8 hướng, xoay tại chỗ, dừng; đi ngang và đi chéo nhờ bánh omni.
- Dashboard dùng được hoàn toàn bằng tay: đổi chế độ, chỉnh tốc độ, dừng khẩn cấp, cài đặt, đổi ngôn ngữ **VI / EN**.
- An toàn: ESP32 tự dừng khi mất lệnh 0,3 s, laptop bỏ lệnh cũ hơn 0,4 s, chỉ một laptop được điều khiển.
- Mỗi lần chạy tự ghi nhật ký (camera, AI, 4 bánh) để phân tích sau.

## Chạy

Cài một lần:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd firmware && pio run -t upload && cd ..      # nạp firmware cho ESP32 (PlatformIO, cắm USB)
```

Mỗi lần chạy:

```bash
cd ~/ai-powered-omni-robot && source .venv/bin/activate
nmcli device wifi connect omni-robot password omnirobot   # bật robot trước; WiFi này không có Internet
python web/server.py                                       # rồi mở http://127.0.0.1:8000/
```

Ô **Robot** xanh là đã kết nối. Chỉ dùng **một** tab dashboard: nếu chưa mở tab nào mà giơ tay trước camera 2 giây,
server tự mở một tab, nên đừng mở thêm. Xong thì nối lại WiFi cũ:
`nmcli connection up "<tên WiFi>"`.

## Cách dùng

Ảnh đã lật gương: "trái" là bên trái của bạn. Mặc định tay phải điều khiển giao diện, tay trái lái robot (đổi trong
**Cài đặt**). Chế độ **Thủ công** chỉ cần một tay (kéo cần lái trên màn hình hoặc phím W A S D, Q E). Chế độ
**Cử chỉ tay** chia vai hai tay.

**Tay không thuận: lái robot**

| Cử chỉ | Robot |
|---|---|
| Ngón trỏ chỉ 8 hướng | Đi theo hướng chỉ (tới, lùi, ngang, chéo) |
| Chữ V chỉ trái / phải | Xoay trái / phải |
| Nắm tay, xòe tay, không thấy tay | Dừng |

**Tay thuận: giao diện**

| Cử chỉ | Tác dụng |
|---|---|
| Chỉ ngón trỏ | Di con trỏ |
| Giữ yên con trỏ trên nút 0,8 s (vòng tròn đầy dần) | Click |
| Giữ yên trên thanh trượt | Nắm thanh; di ngón tay để tăng giảm, giữ yên lần nữa để nhả |
| Duỗi thêm ngón giữa | Click nhanh; giữ rồi di chuyển là kéo |
| Rê 0,5 s lên nút hoặc ô trạng thái | Hiện thẻ giải thích |
| Tư thế khác (xòe, nắm) | Ẩn con trỏ, không bấm nhầm |

Nút **Dừng khẩn cấp** (hoặc phím Space) dừng ngay. Nút **EN / VI** cạnh Cài đặt đổi ngôn ngữ giao diện.
Tắt việc tự mở trình duyệt khi giơ tay: `HAND_OPEN=0 python web/server.py`.

**Chạm góc màn hình:** ở giữa khung camera con trỏ trùng đầu ngón tay; gần mép, con trỏ đi nhanh hơn tay (tối đa
khoảng 1,35 lần, đường cong mượt) để chạm góc màn hình khi tay còn cách mép khung 6%, không bị mất tay.

**Camera:** thu 1280×720 MJPG 30 fps, AI chạy trên bản thu nhỏ 640 px. Camera khác thì đặt `CAMERA_WIDTH`,
`CAMERA_HEIGHT` (ví dụ 640, 480) hoặc `CAMERA_INDEX=1`. Phòng tối làm camera giảm khung hình: bật đèn đủ sáng.

## Kết quả đo trên robot thật

| Hạng mục | Kết quả |
|---|---|
| Camera + nhận diện tay (không có tay) | 29,9 khung/giây, suy luận 18,5 ms |
| Có tay thật, cả hệ thống đang chạy | 18–25,5 khung/giây, suy luận 45–56 ms |
| WiFi laptop – ESP32 (khứ hồi) | trung vị 6,6–8,1 ms |
| Bám tốc độ từng bánh | sai số trung bình 1,5–3,2% tốc độ tối đa |
| Chuyển động robot so với lệnh (từ encoder) | lệch 0,1–2,5% |
| Từ khung camera chốt cử chỉ đến bánh đạt 50% tốc độ | trung vị 427 ms (phần lớn là tăng tốc có chủ ý) |
| Kiểm thử tự động | 55 (logic tay) + 49 (con trỏ trong trình duyệt), đều đạt |

Kết quả âm, báo cáo trung thực: bộ lọc One-Euro và cơ chế neo điểm click giúp nhiều trên bàn tay mô phỏng nhưng gần
như không có lợi trên bàn tay thật (rung chỉ giảm 5%). Mọi số liệu đến từ một robot và một người vận hành; dữ liệu
gốc ở `docs/data/`.

## Tài liệu

| Tài liệu | Tệp |
|---|---|
| Bài nghiên cứu (tiếng Anh và tiếng Việt, mẫu tạp chí Elsevier, 39 tài liệu tham khảo) | `reports/research_paper/paper_en.pdf`, `paper_vi.pdf` |
| Highlights để nộp tạp chí (Elsevier yêu cầu tệp riêng) | `reports/research_paper/highlights.txt` |
| Tài liệu kỹ thuật và thiết kế hệ thống | `reports/technical_document/report_en.pdf`, `report_vi.pdf` |
| Giải thích bài nghiên cứu và cách đọc từng biểu đồ (Word) | `explain/Giai_thich_paper_VI.docx`, `Paper_Explained_EN.docx` |
| Kịch bản thí nghiệm ứng dụng không chạm (chưa chạy) | `docs/app_task_protocol.md` |

Tác giả bài nghiên cứu: Tai Nguyen Anh (Phenikaa University, tác giả liên hệ), Raunak Raj, Sharma B. S S P M và
Bela Shah (Parul University, Ấn Độ).

Dựng lại: `python reports/make_figures.py` và `python reports/session2.py` sinh hình và số liệu vào
`reports/figures/`; PDF dựng bằng Tectonic (`tectonic paper_vi.tex`, bản tiếng Việt cần XeTeX) hoặc TeX Live;
`python explain/build_guides.py` (cần `python-docx`) dựng lại hai file Word.

## Nhật ký mỗi lần chạy

`python web/server.py` tự ghi vào `logs/` (bị gitignore):

| Tệp | Nội dung |
|---|---|
| `run_<giờ>.log` | Mọi chữ server in ra, sự kiện (chế độ, dừng khẩn cấp, tốc độ, robot nối/mất, camera, dashboard), thống kê mỗi 5 giây, tóm tắt cuối phiên |
| `ai_<giờ>.csv` | Mỗi khung camera một dòng: thời gian suy luận, số tay, tư thế con trỏ, cử chỉ, lệnh, vị trí con trỏ |
| `drive_<giờ>.csv` | 20 Hz khi robot nối: lệnh, độ trễ khứ hồi, tốc độ đặt, tốc độ đo và PWM của 4 bánh |

Hai tệp CSV dùng chung đồng hồ nên ghép được. Đọc: `python tests/analyze_run.py logs/ai_<giờ>.csv logs/drive_<giờ>.csv`
hoặc `python tests/analyze_drive_log.py logs/drive_<giờ>.csv`.

## Công cụ kiểm tra

Kê robot lên (bánh không chạm đất) trước khi chạy motor. Lệnh `pio` chạy trong `firmware/`.

| Lệnh | Việc |
|---|---|
| `python tests/test_hands_logic.py` | 55 kiểm tra logic tay bằng bàn tay giả, không cần camera |
| `tests/handcursor_test.html` | 49 kiểm tra con trỏ trong trình duyệt: chạy `python -m http.server` ở thư mục gốc rồi mở trang này |
| `python ai/demo.py` | Xem AI nhận hai tay, vai trò và con trỏ (`left` nếu thuận tay trái) |
| `python tests/snapshot.py` | Chụp khung camera khi đang chạy server: Enter để chụp, hoặc `--every 3` tự chụp mỗi 3 giây. Lưu ảnh sạch và ảnh có khung xương tay vào `logs/snapshots/` |
| `python tests/camera_fps_test.py` | Đo FPS camera theo từng khâu (tắt server trước) |
| `python tests/real_hand_eval.py` | Đo rung và độ lệch click trên bàn tay thật (tắt server trước) |
| `python tests/app_task_marker.py`, `app_task_analyze.py` | Thí nghiệm ứng dụng: đánh dấu mốc khi lái qua đường đi, rồi tính thời gian, lỗi, thao tác dashboard |
| `python communication/robot_link.py` | Gửi lệnh thử tới ESP32 (khi không chạy server) |
| `pio run -e motor_test -t upload -t monitor` | Gõ `1`–`4` chạy từng bánh, `t` đo tốc độ tối đa và vùng chết |
| `pio run -t upload -t monitor` | Firmware chính; gõ `s` chạy kịch bản thử, `g kp ki ff` đổi hệ số điều khiển |

## Phần cứng

ESP32 DevKit V1, 2 mạch L298N, 4 motor GM25-370 (hộp số 1:78, encoder 8112 xung/vòng bánh, cấp 3,3 V), pin 12 V.
Trước khi chạy: sạc đầy pin, kiểm tra dây chân và ốc giữ bánh vào trục. Pin yếu có thể làm ESP32 khởi động lại
khi tăng tốc (robot mất kết nối vài giây) và làm bánh không đạt tốc độ.

![Sơ đồ chân](docs/pinout.png)

| Bánh | PWM | IN1 | IN2 | Encoder A | Encoder B |
|---|---|---|---|---|---|
| Trước trái | 25 | 26 | 27 | 36 | 39 |
| Trước phải | 13 | 23 | 22 | 34 | 35 |
| Sau trái | 21 | 19 | 18 | 32 | 33 |
| Sau phải | 17 | 16 | 4 | 14 | 5 |

## Thư mục

| | |
|---|---|
| `ai/` | camera, nhận diện và phân vai hai tay (`hands.py`), cử chỉ lái (`drive/`), con trỏ (`ui/`) |
| `web/` | server FastAPI, nhật ký chạy, dashboard (`static/`) |
| `communication/` | gửi lệnh tới ESP32 qua UDP |
| `firmware/` | ESP32: WiFi, động học omni, điều khiển bánh; `tools/` chương trình thử motor và encoder |
| `tests/` | kiểm thử, phân tích log, đo camera và tay thật, thí nghiệm ứng dụng |
| `docs/` | sơ đồ chân, dữ liệu đo, kịch bản thí nghiệm ứng dụng |
| `reports/` | bài nghiên cứu và tài liệu kỹ thuật (LaTeX + PDF), script sinh hình |
| `explain/` | file Word giải thích bài nghiên cứu |

## Phiên bản

| Tag | Nội dung |
|---|---|
| `v1.0` | Lái robot bằng một tay (cử chỉ ngón tay) |
| `v2.0` | Hai tay: tay thuận điều khiển giao diện, tay không thuận lái |
| `paper-v1` | Bài nghiên cứu bản đầu gửi thầy hướng dẫn |

Bản hiện tại trên `main` thêm hướng ứng dụng không chạm, bài nghiên cứu v2 và giao diện hai ngôn ngữ.
