# Tổng quan Kiosk 15 ngày (2026-11-06 → 2026-11-20)

Tạo ngày 2026-11-20 từ log, DB và rollout trong `.runtime/` và `output/`. Chỉ có số tổng hợp: không có lời khách, mã thread, mã đơn hay voucher. Giờ theo múi giờ kiosk (UTC+7). Bản trực quan cùng nội dung: artifact "Trend Kiosk 15 ngày".

## Phạm vi dữ liệu theo từng chỉ số

| Chỉ số | Nguồn | Có dữ liệu cho | Giới hạn |
|---|---|---|---|
| Đơn hàng, thanh toán | `trendcoffee.db` (`orders`, `print_jobs`) | Đủ 15 ngày | Không tách được đơn test/nhân viên khỏi đơn khách. |
| Hội thoại, lượt nói | rollout Codex (`codex-home/sessions`, `archived_sessions`) | **Chỉ 11-14 → 11-20** (11-14 từ 21:10) | 11-06 → 11-13: không có bản ghi, nên ghi "–", không phải 0. Đã đối chiếu với `thread_history_1.sqlite` theo vai trò: cùng số thread có lời khách mỗi ngày (28, 50, 11, 48, 36, 8). 116 trong 172 thread đăng ký ngày 11-19 không có file rollout và không có lời khách trong lịch sử. |
| Thời gian Codex, khách → câu trả lời | rollout Codex | 11-14 → 11-20 | Lời khách được ghi sau khi nhận dạng xong, và tác vụ Codex bắt đầu trước đó khoảng 0.2 s, nên hai số này gần bằng nhau. |
| Khách ngừng nói → loa Trend | gate log (`.runtime/voice-gate`, `output/voice-gate-*`) | Chỉ 11-12, 11-16, 11-19, 11-20 | 11-12 và 11-16 là log mẫu đã sao chép, không phải cả ngày. Chỉ có gói có tiếng nói, nên là ước lượng. |
| Gói giọng bị chặn/giữ/bỏ | gate log | 4 ngày như trên | Cùng giới hạn. |
| Lần Trend bị cắt lời, loa dừng, input backlog, camera, checkout | `kiosk-api.log` | 11-06 (từ chiều) → 11-20 | Log không có ngày; đã gán ngày bằng neo (xem dưới). Phần không gán được nằm ở mục "Chưa gán ngày". |
| Phiên khách kết thúc | `kiosk-api.log` | 11-16 → 11-20 | Dòng này chỉ có từ 11-16. |

Gán ngày cho `kiosk-api.log`: neo vào timestamp ISO trong lỗi merchant và vào dòng `Merchant checkout at HH:MM:SS` khớp với `created_at` của đơn; cộng ngày khi giờ trong ngày quay ngược; chỉ nhận khi các neo hai bên cùng ngày. Kiểm tra nhất quán (các dòng checkout là neo nên không phải bằng chứng độc lập): số dòng checkout mỗi ngày bằng số đơn merchant trong DB từ 11-07 đến 11-20 (11-06: 10/30 vì log bắt đầu giữa ngày). Kiểm tra độc lập: trong 134 lần Trend bị cắt lời đã gán ngày từ 11-14, 118 nằm trong khoảng thời gian của một phiên rollout (±60 s); 16 lần còn lại đều thuộc 11-14, ngày rollout chỉ bắt đầu từ 21:10.

## Tóm tắt



- **Hội thoại (11-14 → 11-20):** 181 hội thoại có khách nói, 1,209 lượt; 21 lượt (1.7%) không có câu trả lời nào của Trend trước lượt kế tiếp hoặc khi phiên đóng.
- **Thời gian phản hồi:** một lượt Codex mất trung vị 2.0 s, p90 7.0 s (n=948). Từ lúc lời khách được ghi đến lúc Codex có câu trả lời cuối: trung vị 1.7 s, p90 6.6 s (n=939; 270 trong 1,209 lượt, 22%, không có tác vụ Codex nào, giọng native tự trả lời). Ở phía loa, từ lúc khách ngừng nói đến lúc Trend bắt đầu phát: trung vị 3.4 s, p90 11.4 s (n=215, 4 ngày có gate log). Checkout merchant: trung vị 3.3 s, p90 6.2 s (n=587).
- **Cắt và bỏ:** Trend bị khách cắt lời 1,527 lần, tổng 628 s lời trả lời bị bỏ (trung bình 418 ms mỗi lần). 2,056 lần âm thanh Trend tới khi loa đã dừng nên không phát. 584 lần âm thanh của khách bị từ chối vì `native_input_backlog`. Camera đứng 38 lần, mất 802 frame so với số trình duyệt gửi.
- **Từ chối im lặng (gate giọng):** trong 19,540 gói giọng có log, giữ 9,167 (47%), chặn 6,711 gói vì echo/người khác/chồng tiếng, và 3,662 gói (19%) vì lý do có thể làm mất lời của khách (`silenced_guest_silent`, `silenced_unconfirmed`, `silenced_lip_sync`...). Gate bỏ 1,342 gói im lặng để bù độ trễ.
- **Đơn hàng:** 607 đơn, **59 đã thanh toán (9.7%)**, **548 chưa thanh toán**: 217 QR hết hạn, 319 vẫn ghi "pending" dù đã quá hạn (coi là chưa trả), 10 bị merchant từ chối, 2 chưa chắc/cần xem. Giá trị niêm yết: 3,246,000 VND đã thu, 54,682,000 VND chưa thu.
- "Chưa thanh toán" nghĩa là kiosk chưa từng ghi nhận thanh toán. Merchant trả lời `Order not found` (HTTP 400) cho 225 trong số đó (119 đơn còn pending quá hạn và 106 đơn hết hạn; 20,423 lần kiểm tra bị từ chối trong toàn log), nên với các đơn này kiosk không xác nhận được thanh toán, và số đã thanh toán là mức thấp nhất đã ghi nhận.
- Số đơn 11-11 (115) lớn hơn tổng đơn đã thanh toán của cả 15 ngày (59): lưu lượng test và nhân viên không tách được khỏi khách thật, nên tỷ lệ thanh toán không phải tỷ lệ chuyển đổi của khách.

## Hội thoại

| Ngày | Hội thoại | Lượt khách nói | Lượt không có trả lời | Phiên khách kết thúc | Kiosk được mở (controller) |
|---|---:|---:|---:|---:|---:|
| 11-06 | – | – | – | – | 1 |
| 11-07 | – | – | – | – | 14 |
| 11-08 | – | – | – | – | 2 |
| 11-09 | – | – | – | – | 35 |
| 11-10 | – | – | – | – | 14 |
| 11-11 | – | – | – | – | 20 |
| 11-12 | – | – | – | – | 38 |
| 11-13 | – | – | – | – | 37 |
| 11-14 | 28 | 349 | 6 | – | 5 |
| 11-15 | – | – | – | – | 0 |
| 11-16 | 50 | 177 | 2 | 23 | 20 |
| 11-17 | 11 | 47 | 4 | 21 | 5 |
| 11-18 | 48 | 154 | 2 | 61 | 7 |
| 11-19 | 36 | 322 | 4 | 47 | 36 |
| 11-20 | 8 | 160 | 3 | 5 | 2 |

"Hội thoại" là thread Codex có ít nhất một lời khách. Các thread chỉ mở rồi đóng trong chưa đầy vài giây không tính. Hai thread 09:17 ngày 11-20 có ID gần giống nhau nhưng không dùng chung đoạn thoại nào, nên cộng riêng.

## Thời gian phản hồi

| Ngày | Codex trung vị (s) | Codex p90 (s) | Khách → câu trả lời Codex trung vị (s) | p90 (s) | Khách ngừng nói → loa Trend trung vị (s) | p90 (s) | n | Checkout trung vị (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 11-06 | – | – | – | – | – | – | – | 3.2 |
| 11-07 | – | – | – | – | – | – | – | 3.4 |
| 11-08 | – | – | – | – | – | – | – | 3.6 |
| 11-09 | – | – | – | – | – | – | – | 3.1 |
| 11-10 | – | – | – | – | – | – | – | 3.9 |
| 11-11 | – | – | – | – | – | – | – | 2.7 |
| 11-12 | – | – | – | – | 3.3 | 11.8 | 51 | 3.1 |
| 11-13 | – | – | – | – | – | – | – | 3.9 |
| 11-14 | 1.1 | 1.9 | 0.9 | 1.8 | – | – | – | 4.4 |
| 11-15 | – | – | – | – | – | – | – | – |
| 11-16 | 4.6 | 8.8 | 4.1 | 8.9 | 0.6 | 14.1 | 25 | 3.8 |
| 11-17 | 5.0 | 9.8 | 4.5 | 9.5 | – | – | – | 6.0 |
| 11-18 | 4.6 | 9.6 | 4.3 | 8.6 | – | – | – | 6.5 |
| 11-19 | 3.4 | 8.0 | 3.1 | 7.8 | 3.8 | 10.7 | 100 | 3.2 |
| 11-20 | 1.5 | 4.7 | 1.2 | 4.5 | 2.9 | 9.4 | 39 | 3.2 |

Ba phép đo khác nhau, không cộng được với nhau:

- **Codex:** `task_started` → `task_complete` của lượt realtime.
- **Khách → câu trả lời Codex:** từ timestamp lời khách đến `task_complete`, ghép với tác vụ Codex bắt đầu từ 3 s trước đến 2 s sau lời khách (89% cặp lệch −0.6 → −0.2 s). Lượt không có tác vụ như vậy (270) do giọng native tự trả lời và không tính.
- **Khách ngừng nói → loa Trend:** từ gói giọng khách cuối được giữ đến lần `playing` chuyển sang đúng. Log chỉ ghi gói có tiếng nói nên điểm bắt đầu phát có thể trễ vài gói (khoảng 80 ms mỗi gói). Chỉ có 4 ngày; 11-16 chỉ có 25 mẫu.

Trend không có số "xác nhận đầu tiên" riêng: giọng native bắt đầu trả lời gần như cùng lúc bản ghi lời khách xuất hiện (trung vị −18 ms), nên timestamp rollout không đo được độ trễ xác nhận.

## Frame và âm thanh bị cắt

| Ngày | Trend bị khách cắt lời | ms trả lời bị cắt | Âm thanh Trend tới khi loa dừng | Âm thanh khách bị từ chối (input backlog) | Camera đứng | Frame camera mất | Gói gate bỏ | Chunk tách người nói bị bỏ |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 11-06 | 38 | 15,540 | 37 | 0 | 0 | 0 | – | 0 |
| 11-07 | 78 | 31,400 | 71 | 38 | 10 | 162 | – | 16 |
| 11-08 | 9 | 3,660 | 9 | 0 | 0 | 0 | – | 0 |
| 11-09 | 284 | 119,600 | 230 | 47 | 0 | 0 | – | 23 |
| 11-10 | 258 | 106,100 | 213 | 73 | 0 | 0 | – | 34 |
| 11-11 | 393 | 165,520 | 365 | 43 | 0 | 0 | – | 48 |
| 11-12 | 288 | 117,660 | 342 | 39 | 0 | 0 | 695 | – |
| 11-13 | 45 | 12,380 | 200 | 192 | 28 | 640 | – | – |
| 11-14 | 16 | 6,560 | 74 | 16 | 0 | 0 | – | – |
| 11-15 | 0 | 0 | 0 | 0 | 0 | 0 | – | – |
| 11-16 | 43 | 16,940 | 161 | 8 | 0 | 0 | 173 | – |
| 11-17 | 10 | 3,500 | 42 | 85 | 0 | 0 | – | – |
| 11-18 | 27 | 13,720 | 129 | 19 | 0 | 0 | – | – |
| 11-19 | 22 | 6,780 | 141 | 24 | 0 | 0 | 263 | – |
| 11-20 | 16 | 8,860 | 42 | 0 | 0 | 0 | 211 | – |

- **Trend bị cắt lời:** `A guest turn cut Trend off ...; N ms of the reply dropped`. 23 lần không đo được số ms.
- **Loa dừng:** `Trend's reply audio arrived ... while the speaker was stopped; it is not played`.
- **Input backlog:** `native_input_backlog`, âm thanh của khách bị từ chối vì hàng đợi đầy.
- **Camera:** `Device camera stalled ... after N frames (browser sent M)`; frame mất = M − N.
- **Gói gate bỏ:** gói im lặng bị bỏ để trả lại độ trễ của gói đã thả (`dropped`, cộng dồn mỗi phiên).
- **Chunk tách người nói bị bỏ** (`SpeakerStream: diarizer behind realtime; dropped a chunk`, 343 dòng trong `av-worker.log`): chỉ các dòng NeMo khi worker khởi động mới có ngày, và chúng dừng sau 11-11. Số theo ngày chỉ có cho 11-06 → 11-11; các ngày sau ghi "–" (không phải 0).

## Từ chối im lặng của gate giọng

| Ngày | Gói giọng | Giữ | Chặn (echo/người khác/chồng) | Chặn (có thể là khách) | Trễ (late) |
|---|---:|---:|---:|---:|---:|
| 11-06 | – | – | – | – | – |
| 11-07 | – | – | – | – | – |
| 11-08 | – | – | – | – | – |
| 11-09 | – | – | – | – | – |
| 11-10 | – | – | – | – | – |
| 11-11 | – | – | – | – | – |
| 11-12 | 4,751 | 2,493 | 1,261 | 997 | 1,783 |
| 11-13 | – | – | – | – | – |
| 11-14 | – | – | – | – | – |
| 11-15 | – | – | – | – | – |
| 11-16 | 2,675 | 1,825 | 423 | 427 | 644 |
| 11-17 | – | – | – | – | – |
| 11-18 | – | – | – | – | – |
| 11-19 | 7,695 | 3,345 | 3,299 | 1,051 | 1,978 |
| 11-20 | 4,419 | 1,504 | 1,728 | 1,187 | 1,653 |

Chỉ có 4 ngày. Lý do toàn kỳ (đã khử trùng lặp):

| Lý do | Gói |
|---|---:|
| `silenced_echo` | 5,635 |
| `kept_confirmed` | 5,324 |
| `kept_asd` | 1,952 |
| `silenced_guest_silent` | 1,768 |
| `silenced_unconfirmed` | 1,303 |
| `kept_barge_in` | 1,138 |
| `silenced_other_voice` | 975 |
| `separated` | 231 |
| `silenced_lip_sync` | 222 |
| `kept_asd_short` | 193 |
| `silenced_uncertain` | 169 |
| `kept_voice` | 114 |
| `silenced_overlap` | 101 |
| `kept_lead_in` | 94 |

Cách chia "chặn bình thường" (echo, người khác, chồng tiếng) và "có thể là khách" (guest_silent, unconfirmed, lip_sync, uncertain, hold_limit, preroll_limit, owner_changed, hidden_unknown) là phân loại của báo cáo này, không phải nhãn của gate. Nó cho biết lượng lời có thể bị mất, không chứng minh đó là lời khách.

## Đơn hàng: có và không thanh toán

| Ngày | Đơn | Đã thanh toán | Chưa thanh toán | QR hết hạn | Còn "pending" quá hạn | Merchant từ chối | Khác | VND đã thu | VND chưa thu |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 11-06 | 30 | 5 | 25 | 8 | 17 | 0 | 0 | 175,000 | 1,964,000 |
| 11-07 | 27 | 0 | 27 | 8 | 16 | 3 | 0 | 0 | 3,010,000 |
| 11-08 | 3 | 0 | 3 | 0 | 3 | 0 | 0 | 0 | 432,000 |
| 11-09 | 74 | 3 | 71 | 20 | 51 | 0 | 0 | 145,000 | 6,057,000 |
| 11-10 | 67 | 8 | 59 | 20 | 39 | 0 | 0 | 380,000 | 5,319,000 |
| 11-11 | 115 | 14 | 101 | 39 | 59 | 3 | 0 | 885,000 | 8,456,000 |
| 11-12 | 103 | 6 | 97 | 39 | 56 | 2 | 0 | 278,000 | 8,683,000 |
| 11-13 | 38 | 4 | 34 | 17 | 16 | 0 | 1 | 233,000 | 5,647,000 |
| 11-14 | 11 | 1 | 10 | 9 | 1 | 0 | 0 | 35,000 | 620,000 |
| 11-15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 11-16 | 37 | 3 | 34 | 16 | 18 | 0 | 0 | 139,000 | 2,734,000 |
| 11-17 | 15 | 3 | 12 | 10 | 2 | 0 | 0 | 208,000 | 615,000 |
| 11-18 | 27 | 4 | 23 | 15 | 7 | 0 | 1 | 172,000 | 2,914,000 |
| 11-19 | 52 | 5 | 47 | 15 | 30 | 2 | 0 | 381,000 | 7,918,000 |
| 11-20 | 8 | 3 | 5 | 1 | 4 | 0 | 0 | 215,000 | 313,000 |

- **Đã thanh toán:** `payment_status = paid`, khớp 100% với `print_jobs.state = completed`.
- **Chưa thanh toán:** mọi đơn còn lại. "Pending quá hạn" là đơn lưu `pending` nhưng `expires_at` đã qua; coi là chưa thanh toán.
- Không có đơn `local_queue_only` nào trong 15 ngày.

## Chưa gán ngày

Các sự kiện trong `kiosk-api.log` không thể gán ngày chắc chắn, nên không nằm trong bảng ngày (không đoán ngày):

| Sự kiện | Số lần chưa gán ngày |
|---|---:|
| Trend bị cắt lời | 134 |
| Âm thanh tới khi loa dừng | 126 |
| Input backlog | 38 |
| Camera đứng | 137 |
| Voice connection failed | 1,302 |
| Idle voice preparation failed | 1,891 |
| Controller attached | 94 |

Phần chưa gán ngày có thể gồm cả sự kiện trước 11-06, vì dòng có giờ đầu tiên trong log chỉ xuất hiện từ khoảng dòng 113,500. Hai dòng "voice connection failed" và "idle voice preparation failed" phần lớn nằm ở khoảng kiosk rảnh, không có dòng có giờ ở hai bên. Tổng trong log nhiều hơn số đã gán ngày (67 lần trong 15 ngày), nên con số theo ngày của hai chỉ số này là cận dưới.

## Cách tái lập

Các script nằm trong thư mục tạm của phiên (không commit). Phép đo: rollout Codex phân tích bằng `timestamp` bản ghi và thời gian trong ID UUIDv7 (đã kiểm với một thread mẫu: thời gian giải mã từ ID lệch 30 ms so với `session_meta`); gate log khử trùng lặp theo hash file và (`t`, `owner`, `reason`); DB mở chế độ chỉ đọc.
