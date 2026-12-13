# Thu giọng nhóm khách quanh kiosk

Đề xuất ngày 13/12/2026. Mục tiêu là giữ lời của mọi khách đang nói trong phạm vi giữ phiên, kể cả khi người mở phiên im lặng. Kiosk vẫn gửi một luồng âm thanh cho một cuộc hội thoại và một giỏ hàng.

## Ca quyết định

An mở phiên ở 0,6 m. Bình đứng cạnh ở 0,85 m và nói “thêm một ly ít đá”. An im lặng. Một người ở 1,6 m nói cùng lúc. Kết quả mong muốn là giữ câu của Bình, giữ An làm chủ phiên và loại giọng xa. Nếu không xác định được nguồn của Bình thì bỏ đoạn chồng tiếng chưa xác minh. Các phần trước và sau đoạn đó vẫn được xét riêng.

## Điểm cần thay đổi

- [Visual](../../Visual/domain/active_speaker.py) ghim Light-ASD vào một track. Đổi track sẽ xóa bộ đệm hình môi. Cần giữ cửa sổ đồng thời cho nhiều người để bảo toàn đầu câu khi đổi lượt.
- [GateSession](../../trendcoffee/gate_session.py) đã cho phép nhóm ở gần. Nhánh tách giọng khi gần và xa cùng nói vẫn dựa vào chủ phiên. [VoiceGate](../../trendcoffee/voice_gate.py) nhận một điểm giọng của chủ phiên và một nhãn phạm vi cho mỗi gói.
- [MossFormer2](../../Audio/src/audio/infrastructure/tse/mossformer2_separator.py) tính các nguồn rồi chọn một nguồn theo mẫu tham chiếu. Cần cho phép đối chiếu tất cả nguồn với các thành viên hợp lệ trước khi loại nguồn.

## Luồng đề xuất

```mermaid
flowchart TD
    P["Chủ phiên và khoảng cách giữ phiên"] --> G
    V["Camera, liveness, track, khoảng cách"] --> G["Thành viên hợp lệ ở thời điểm gói âm"]
    V --> L["Light-ASD và bộ đệm môi riêng từng track"]
    A["Mic sau khử vọng và giảm nhiễu"] --> L
    A --> D["VAD và bộ đệm âm thanh dùng chung"]
    D --> R["VoiceGate xét người đang nói"]
    L --> R
    G --> R
    C["Mẫu giọng tạm thời từng người"] --> R
    R -->|Chỉ nhóm gần nói| K["Giữ âm gốc một lần"]
    R -->|Chưa rõ nguồn khi đến hạn phát| Z["Im lặng"]
    R -->|Chỉ người xa nói| Z
    R -->|Gần và xa cùng nói| S["Tách và gán nguồn cho người gần"]
    C --> S
    S -->|Xác minh được| M["Ghép các nguồn hợp lệ, giới hạn đỉnh"]
    S -->|Không xác minh được| Z
    K --> O["Một luồng PCM đúng thứ tự"]
    M --> O
    Z --> O
```

### 1. Tách quyền giữ phiên khỏi quyền nói

- Giữ nguyên quy tắc mở và đóng phiên. Chụp `presence_stay_m` khi bắt đầu. Cấu hình hiện tại mở ở 0,7 m và dùng điều kiện `0 < distance_m < 1.0` để giữ người trong vùng. Đúng 1 m là ngoài vùng.
- Với mỗi khung 10 ms, dùng bằng chứng hình ảnh còn hiệu lực của cùng luồng. Tập người được nói gồm các track đã xác nhận là người thật, có mặt và đủ gần. Xét cả các track ngoài vùng để phát hiện giọng xen vào. Người ở xa đứng yên không tự động làm mất tiếng nhóm gần.
- Tách `owner_id`, `eligible_ids` và `speaking_ids`. Đổi lượt nói không gọi `set_owner()`. Việc chấp nhận giọng không cấp quyền xác thực hay thanh toán. Khi phiên đóng, hủy mọi yêu cầu cũ và xóa các mẫu tạm.

### 2. Giữ bằng chứng riêng cho từng người

- Dùng chung âm thanh, giữ riêng hình môi, điểm Light-ASD theo thời gian và mẫu giọng theo khóa phiên, luồng, track và lần xuất hiện. Không kế thừa mẫu khi tracker tái sử dụng ID. Kết quả bất đồng bộ phải khớp khóa và khoảng thời gian của yêu cầu.
- Thử gom nhiều khuôn mặt trong cùng một lượt chạy GPU nếu mô hình hỗ trợ. Theo dõi cả người ngoài vùng có dấu hiệu nói. Chuyển động miệng giúp ưu tiên tính ASD. Khi nguồn chưa rõ, riêng chuyển động miệng chưa đủ để cho qua âm thanh lẫn giọng xa.
- CAM++ chỉ học từ đoạn một người gần nói rõ, khớp môi, không có giọng chồng hoặc âm phát từ kiosk. Giữ mẫu riêng trong RAM. Khách mới được nói ngay khi có bằng chứng hình và âm rõ. Điểm thấp so với An không được dùng để chặn Bình. Không trung bình hóa các mẫu thành một giọng nhóm.

### 3. Chọn âm thanh cho từng gói

| Bằng chứng | Cách xử lý |
|---|---|
| Một hoặc nhiều người gần nói, không có dấu hiệu giọng ngoài nhóm | Giữ bản thu gốc một lần, kể cả khi hai khách nói chồng nhau. |
| Một người đang nói có điểm CAM++ hoặc ASD giảm ngắn | Duy trì trạng thái khi bằng chứng cùng người còn hiệu lực và không có giọng xa. Quyết định trong hạn phát của khung hiện tại. |
| Đổi lượt giữa hai khách gần | Xét ngay người mới. Kết quả của Bình không xác nhận đoạn đang chờ của An. |
| Một người gần và một giọng xa | Ưu tiên AV-MossFormer2 với môi của người gần đang nói. Nếu thiếu hình môi và có mẫu sạch, dùng MossFormer2 rồi đối chiếu nguồn. |
| Nhiều người gần và giọng xa | Tách các nguồn một lần trên cùng cửa sổ. Chỉ giữ từng nguồn gán được cho một thành viên hợp lệ. Nếu thiếu nguồn, giữ phần xác minh được và ghi nhận phần mất. |
| Chỉ có giọng xa, không có phiên hợp lệ hoặc hình ảnh quá cũ | Gửi im lặng. Không dùng thời gian chờ rời phiên để tiếp tục nhận giọng xa. |

Khi so khớp, dùng cùng bộ tạo embedding cho nguồn và mẫu tham chiếu. Mỗi nguồn chỉ được chọn một lần. Kiểm tra độ khớp, chênh lệch với ứng viên thứ hai và tính liên tục giữa các cửa sổ. Hiệu chuẩn ngưỡng trên bản ghi kiosk. Nếu phát hiện giọng xa, cấm trả lại âm gốc khi tách lỗi, quá hạn hoặc kết quả không đủ tin cậy, kể cả ở phần làm mượt đầu và cuối gói. Không cộng nhiều bản tách có thể chứa cùng một giọng.

## Streaming với mục tiêu khoảng 30 ms

Đo từ mẫu PCM đầu tiên của khung tại đầu vào ứng dụng đến khi `FilteredTrack.recv()` trả khung tương ứng cho WebRTC. Mục tiêu thử nghiệm là p95 ≤ 30 ms khi nhóm gần nói rõ trong phiên đã hoạt động. Đo riêng độ trễ trước ứng dụng (mic, driver, khử vọng, giảm nhiễu), mạng và thời gian AI trả lời. Đầu câu, đổi người và đoạn chồng tiếng phải báo cáo riêng.

### Nhịp thu, xử lý và phát

| Công đoạn | Thiết kế | Ngân sách từ mẫu đầu |
|---|---|---:|
| AudioWorklet | PCM mono 16 kHz, signed 16 bit. Đẩy 160 mẫu, 320 byte mỗi 10 ms | 10 ms |
| VoiceGate | Xét mỗi khung 10 ms ngay khi nhận, song song với thu khung kế tiếp | 20 ms khi đủ hai khung |
| Truyền và quyết định | Đưa khung thứ hai qua IPC và gate, dùng kết quả hình và âm đã sẵn sàng | 25 ms |
| WebRTC | Ghép hai khung liên tiếp thành 320 mẫu, 640 byte. Trả đúng nhịp 20 ms | 30 ms |

Hai khung 10 ms tạo một khung phát 20 ms. Ngân sách là **20 ms thu + 5 ms xử lý phần còn lại + 5 ms dự phòng lịch phát**. Các số này là mục tiêu thiết kế. Cần đồng bộ pha phát với luồng thu. Nếu hai đồng hồ chạy lệch pha, chỉ riêng chờ lượt phát tiếp theo đã có thể tốn gần 20 ms.

### Những chỗ phải thay đổi cùng nhau

- [AudioWorklet](../../frontend/public/voice-capture.js) hiện gom 1.280 mẫu trước khi gửi. Chuyển sang 160 mẫu ở mọi lần cấp phát, đặt lại và kiểm tra ngưỡng. Gắn số thứ tự mẫu và mã phiên. Đo chi phí 100 lần gửi mỗi giây.
- [Kiosk](../../trendcoffee/kiosk.py) và [đầu vào WebRTC](../../trendcoffee/native_peer.py) đang kiểm tra gói 2.560 byte. Thống nhất định dạng mới trên đường truyền, worker và gate. Tính tồn đọng theo số mẫu. Không để bất kỳ bộ chuyển đổi nào gom lại 80 ms trên đường phát.
- `FilteredTrack.recv()` đã phát 20 ms. Đổi `push()` và bộ đệm để đọc đủ hai khung theo số thứ tự, chèn im lặng đúng vị trí khung thiếu và bỏ khung đến muộn. Dùng đồng hồ mẫu liên tục kể cả lúc im lặng. Căn pha qua chuỗi khung đầu phiên, đo trôi đồng hồ và độ lệch lịch thực tế.
- [VoiceGate](../../trendcoffee/voice_gate.py) cần tách thời lượng vật lý khỏi số gói. Giữ thời gian của cửa sổ phân tích, ngưỡng ngắt lời và thời gian làm mượt theo ms hoặc số mẫu. Kiểm tra lại các ngưỡng phụ thuộc số gói khi đổi nhịp.

### Hai đường xử lý song song

1. **Âm thanh thời gian thực.** Mỗi 10 ms, đọc trạng thái nhóm đã xác nhận, độ mới của hình, tín hiệu giọng và mức nghi ngờ có nguồn xa. Giữ ngay âm gốc khi đủ bằng chứng nhóm gần. Khi điểm CAM++ giảm ngắn, có thể giữ trạng thái người đang nói nếu bằng chứng cùng người vẫn hợp lệ. Dừng ngay khi phát hiện người đó ra ngoài vùng hoặc có giọng xa xen vào. Không giữ PCM chờ thêm 80–160 ms.
2. **Phân tích liên tục.** Light-ASD, VAD, CAM++ và bộ tách đọc bộ đệm lịch sử theo cửa sổ riêng. Dùng kết quả đúng phiên, track và khoảng thời gian. Không đợi CUDA hay ảnh tiếp theo trên đường phát. Đổi nhịp vận chuyển không buộc mô hình phải nhận khung 10 ms. Mốc chờ ASD 120 ms hiện tại phải nằm ngoài đường phát.
3. **Khi chưa rõ nguồn.** Nếu thiếu bằng chứng hợp lệ hoặc phát hiện gần và xa nói chồng, chỉ giữ âm đã xác minh kịp hạn. Nếu hết hạn, gửi im lặng và ghi nhận phần lời mất. Không thể thu hồi âm đã gửi trước khi phát hiện giọng xa. Đo riêng rò giọng lúc bắt đầu nói xen và mất âm đầu của người mới tham gia.
4. **Tách giọng.** MossFormer2 hiện gom sáu gói 80 ms cho một lượt đầy đủ. Gói đầu có thể chờ thêm 400 ms trước suy luận. Dùng cấu hình đó để đối chiếu ngoại tuyến. Để giữ giọng chồng trong 30 ms cần thử bộ tách nhân quả có trạng thái, cập nhật mỗi 10 ms trên lịch sử, đo đủ thời gian chờ, suy luận và đồng bộ. Không mặc định mô hình hiện tại đáp ứng được.

### Điều kiện kiểm chứng

Ghi thời điểm mẫu đầu, thời điểm worker nhận khung, lúc quyết định và lúc `recv()` trả khung. Quy đổi đồng hồ trình duyệt và tiến trình máy chủ về cùng mốc, báo cáo sai số. Chạy thử với 1–3 người gần, đổi lượt liên tục, giọng xa đột ngột, camera chậm, GPU bận và mất khung. Báo cáo p50/p95/p99, tỷ lệ quá hạn, lời gần bị mất và giọng xa lọt qua trên cùng bộ âm có nhãn. Đếm cả gói bị thay bằng im lặng. Không tính im lặng thay lời là một lần chuyển lời thành công.

### Mốc đo ban đầu

Trong 30 log cũ ở `.runtime/voice-gate/` từ `gate-205121-70.jsonl` đến `gate-181916-430.jsonl` theo thời gian sửa tệp, có 7.046 dòng. Chọn 3.208 dòng có cả `accepted` và `speech`. Tính p50 và p95 theo thứ hạng làm tròn lên trên trường `delay_ms`.

| Quyết định | Số gói | p50 | p95 |
|---|---:|---:|---:|
| Tất cả gói lời được giữ | 3.208 | 7,3 ms | 776,1 ms |
| `kept_solo_fast` | 1.003 | 6,3 ms | 87,5 ms |
| `kept_confirmed` | 1.005 | 6,9 ms | 266,4 ms |
| `separated` | 528 | 663,5 ms | 1.008,4 ms |

`delay_ms` bắt đầu khi worker đã có gói và kết thúc trước khi gọi hàm chuyển PCM. Các log này thiếu `voice_scope`, do đó chưa đo được hiệu năng Group Target mới. Cần báo cáo cả tỷ lệ gói lời gần bị chặn do hết hạn và số giây giọng xa lọt qua. Báo cáo riêng lời rõ, đổi người và nói chồng để tránh đạt chỉ tiêu tốc độ bằng cách bỏ lời khách.

## Triển khai và kiểm chứng

1. Chạy song song để ghi quyết định giả lập, chưa đổi âm gửi đi. Đo chi phí GPU, độ trễ p50/p95 và số gói trễ với 1, 2, 3 người gần và người ngoài vùng. Ưu tiên tính ASD đúng hạn. Giới hạn hàng đợi tách giọng.
2. Bật xử lý nhóm gần trước. Kiểm tra đổi lượt, cùng nói, khách chưa có mẫu, chủ phiên im lặng, khách ở 0,99 m, 1,00 m và 1,01 m, mất hình, đổi ID và kiosk đang phát lời.
3. Bật tách nhiều nguồn sau khi phát lại bản ghi có nhãn từng người. Đo riêng thời lượng mất tiếng của chủ phiên và của từng người đi cùng, số mili giây mất đầu câu, thời lượng giọng xa lọt qua và độ đúng của món, số lượng, tùy chọn. Đối chiếu cùng đoạn âm với phiên bản hiện tại. Không chấp nhận giảm mất tiếng bằng cách tăng lọt giọng xa.

Kiểm thử bắt buộc khi tách lỗi hoặc quá hạn phải cho ra toàn số 0 ở đoạn bị chặn. Với mic đơn và người ở ngoài khung hình, hệ thống có thể thiếu bằng chứng về khoảng cách. Cần đo riêng tình huống này.
