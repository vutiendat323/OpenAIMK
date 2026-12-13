# Tách giọng liên tục cho nhóm khách trong 1 m

Nghiên cứu ngày 13/12/2026. Mục tiêu là giữ cả nhóm khách ở gần trong cùng một luồng PCM, kể cả khi người ở xa nói xen. Độ trễ cần đo từ mẫu PCM đầu khung ở đầu vào ứng dụng đến khi WebRTC nhận khung 20 ms tương ứng. Mục tiêu p95 khoảng 30 ms. Chưa có kết quả suy luận trên kiosk cho các mô hình dưới đây.

## Lựa chọn

Ưu tiên thử **tách theo khoảng cách**. Nhãn đích khi hai người gần cùng nói là tổng hai giọng gần. Cách này tránh phải nhận dạng từng khách rồi ghép lại. Nếu bắt buộc hoàn toàn causal, mỗi quyết định chỉ được dùng dữ liệu đã thu đến cuối khung đang xử lý. Mô hình vẫn tốn thời gian gom khung và suy luận. Nếu cho phép nhìn trước vài mili giây, cần cộng thời gian đó vào ngân sách.

| Hướng | Bằng chứng | Quyết định cho kiosk |
|---|---|---|
| [Sound Bubble](https://github.com/chentuochao/Sound_Bubble) | Giữ nhiều nguồn theo bán kính 1–2 m. Nhóm tác giả công bố độ trễ thuật toán 12 ms và thời gian xử lý 6,36 ms mỗi bước 8 ms trên CPU nhúng. Có mã và checkpoint cho thí nghiệm tổng hợp. | Khớp mục tiêu nhất khi có mảng micro. [Cấu hình mẫu](https://github.com/chentuochao/Sound_Bubble/blob/main/syn_experiments/finetune_stage.json) dùng 6 kênh, 24 kHz, bước 192 mẫu và 96 mẫu nhìn trước. [Mã suy luận](https://github.com/chentuochao/Sound_Bubble/blob/main/src/models/tfgridnet_realtime_clean_dis_embd3/net.py) giữ trạng thái qua các bước. Cần hiệu chỉnh theo hình học micro kiosk. |
| [BASNet](https://arxiv.org/pdf/2401.08864) | Hai micro, mạng causal, cửa sổ 20 ms và bước 10 ms ở 16 kHz. [Ví dụ âm thanh của tác giả](https://google-research.github.io/seanet/basnet/). | Phù hợp để nghiên cứu thu vùng trước kiosk nếu hai kênh thực sự độc lập. Chọn theo **góc**, nên người xa đứng sau khách vẫn có thể lọt. Chưa xác minh được checkpoint sẵn dùng. |
| [Tách giọng mono bằng CRUSE](https://arxiv.org/pdf/2303.07569) | Các khối causal xử lý ồn, tách từng người và khử vang. Dùng dữ liệu hiện tại và quá khứ. | Phù hợp để nghiên cứu khi chỉ có một kênh. Phải xác định người nào thuộc nhóm rồi ghép nguồn. Chưa xác minh được checkpoint sẵn dùng hoặc độ trễ toàn tuyến 30 ms. |
| [Distance-Based Sound Separation](https://arxiv.org/abs/2207.00562) | Thử tách gần và xa với một kênh trong phòng mô phỏng có vang. | Là cơ sở để thử huấn luyện mono theo khoảng cách. Kết quả chưa chứng minh được khả năng streaming ở kiosk thật. |
| [Nearfield](https://github.com/Ground-State-Foundry/nearfield), [Hush](https://github.com/pulp-vision/Hush), [Falcon](https://github.com/JusperLee/Falcon) | Nearfield fast công bố 48 ms. Hush nhắm một người nói. Falcon Studio xuất từng đoạn 500 ms theo hình môi của một người. | Loại khỏi thử nghiệm chính do vượt hạn hoặc nguy cơ cắt người đi cùng. |

## Kiểm tra thiết bị tại máy

ALSA báo Generalplus đang chạy mono 48 kHz. C920 đang dừng và khai báo hai kênh ở 16, 24 hoặc 32 kHz. GPU là RTX 3060 12 GB. Chưa thu thử, chưa xác nhận tín hiệu trái và phải đủ khác biệt cho định hướng. Không nhân bản một kênh thành sáu kênh. Cũng không giả định hai thiết bị USB riêng lẻ có chung đồng hồ lấy mẫu.

## Độ trễ khi ghép khung

Mô phỏng riêng việc gom mẫu cho cấu hình Sound Bubble ở trên, với khung WebRTC 20 ms. Giả định nguồn, bộ tách và WebRTC bắt đầu cùng mốc. Ở bước i tính từ 1, cần âm đến thời điểm 8i + 4 ms. Làm tròn lên tới lần giao dữ liệu tiếp theo. Mỗi bước chạy tuần tự ngay khi đủ mẫu và bước trước đã xong. Một khung phát sẵn sàng khi đã xử lý đủ mẫu tới cuối khung. Mô phỏng 100 khung.

| Nhịp giao mẫu cho bộ tách | Nếu bỏ qua thời gian tính | Nếu giả định 2 ms mỗi bước |
|---|---:|---:|
| 10 ms | 30 ms | 32 ms |
| 4 ms | 24–28 ms | 26–30 ms |

Đây là thời gian tính từ mẫu đầu khung đến khi đủ âm đầu ra, chưa gồm IPC, đổi tần số lấy mẫu, khử vọng và chờ lịch WebRTC. Mốc 2 ms là giả định, không phải số đo GPU. Nếu thử mô hình này, cấp mẫu bằng bộ đệm vòng ở nhịp tối đa 4 ms và giữ nhịp WebRTC 20 ms. Không cần tạo một yêu cầu mạng cho mỗi lần cấp mẫu. Muốn đạt 30 ms ổn định, có thể cần bước mô hình chia hết 20 ms hoặc ít nhìn trước hơn.

## Thử nghiệm nhỏ nhất để quyết định

1. Giữ Generalplus làm mốc so sánh. Trên bản thu thử có sự đồng ý của người tham gia, kiểm tra hai kênh C920 với nguồn bên trái và bên phải. Xác nhận tín hiệu không bị trộn mono, chênh lệch thời gian đổi dấu theo hướng và hai kênh không bị trôi.
2. Thử một khách ở 0,6 m, người đi cùng ở 0,85 m và người ngoài nhóm ở 1,6 m. Lần lượt nói riêng, đổi lượt rồi nói chồng. Lặp lại khi người xa đứng đúng hướng sau khách và khi người gần nói nhỏ hơn người xa. Tình huống cùng hướng quyết định có cần mô hình theo khoảng cách.
3. Đo thời lượng lời bị mất riêng từng khách, giọng xa lọt qua, độ đúng của món và số lượng, p50/p95/p99 tới WebRTC và tỷ lệ trễ hạn. Đếm cả lời mất do thay bằng im lặng. Đo khi camera và GPU cùng hoạt động.
4. Nếu thu theo góc đạt yêu cầu, giữ phương án hai kênh. Nếu vẫn lọt giọng cùng hướng, thử Sound Bubble trên mảng đồng bộ phù hợp hoặc huấn luyện lại cho hình học thực. Giữ bộ tách ngoài đường âm chính đến khi vừa đạt mục tiêu thời gian vừa giữ được lời người đi cùng.
