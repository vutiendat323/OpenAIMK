# So sánh dự án âm thanh cho kiosk theo mức sử dụng

Ngày 13/12/2026. Mẫu chọn theo [bài toán nhóm trong 1 m](causal-group-voice.md). Các con số lấy trực tiếp từ API công khai. Đây là hai bảng độc lập, không phải xếp hạng toàn bộ kho mô hình.

## Model theo lượt tải 30 ngày

| Model trên Hugging Face | Lượt tải | Likes | Repo GitHub liên quan | Stars | Forks | Ý nghĩa với kiosk |
|---|---:|---:|---|---:|---:|---|
| [ai-coustics/quail-voice-focus](https://huggingface.co/ai-coustics/quail-voice-focus) | 13.082.621 | 33 | [ai-coustics/aic-sdk-py](https://github.com/ai-coustics/aic-sdk-py) | 22 | 6 | Ưu tiên giọng chính, có thể mất lời người đi cùng. |
| [inworld/voice-isolator](https://huggingface.co/inworld/voice-isolator) | 78.857 | 921 | [inworld-ai/voice-isolator](https://github.com/inworld-ai/voice-isolator) | 690 | 61 | Tách giọng khỏi nền. Bản streaming nhìn trước 20 ms, không chọn người theo khoảng cách. |
| [ai-coustics/quail-multi-speaker](https://huggingface.co/ai-coustics/quail-multi-speaker) | 21.898 | 18 | [ai-coustics/aic-sdk-py](https://github.com/ai-coustics/aic-sdk-py) | 22 | 6 | Giữ mọi người nói, kể cả người ở xa. Nhà cung cấp công bố 30 ms, cần khóa SDK. |
| [ai-coustics/rook-multi-speaker](https://huggingface.co/ai-coustics/rook-multi-speaker) | 9.034 | 18 | [ai-coustics/aic-sdk-py](https://github.com/ai-coustics/aic-sdk-py) | 22 | 6 | Tối ưu cho người nghe cuộc gọi. Hãng ưu tiên Quail cho AI. |
| [speechbrain/sepformer-whamr16k](https://huggingface.co/speechbrain/sepformer-whamr16k) | 8.799 | 14 | [speechbrain/speechbrain](https://github.com/speechbrain/speechbrain) | 11.982 | 1.774 | Tách nguồn. Số sao thuộc cả SpeechBrain. |
| [alibabasglab/mossformer2-librimix-2spk](https://huggingface.co/alibabasglab/mossformer2-librimix-2spk) | 7.456 | 3 | [alibabasglab/MossFormer2](https://github.com/alibabasglab/MossFormer2) | 199 | 12 | Bản hai nguồn. GitHub là kho mẫu âm thanh. |
| [JusperLee/Falcon](https://huggingface.co/JusperLee/Falcon) | 4.319 | 6 | [JusperLee/Falcon](https://github.com/JusperLee/Falcon) | 86 | 8 | Tách theo môi từng người. Studio xuất theo bước 500 ms. |
| [arbazsiddiqui/voxlock](https://huggingface.co/arbazsiddiqui/voxlock) | 3.934 | 61 | [arbazsiddiqui/voxlock](https://github.com/arbazsiddiqui/voxlock) | 146 | 13 | Ưu tiên một giọng mục tiêu. |
| [soniqo/DeepFilterNet3-ONNX](https://huggingface.co/soniqo/DeepFilterNet3-ONNX) | 1.295 | 6 | [Rikorose/DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) | 5.224 | 580 | Bản ONNX cộng đồng. GitHub là dự án gốc khử nhiễu. |
| [Ceva-IP/DPDFNet](https://huggingface.co/Ceva-IP/DPDFNet) | 766 | 31 | [ceva-ip/DPDFNet](https://github.com/ceva-ip/DPDFNet) | 387 | 34 | Khử nhiễu streaming. Không có bộ chọn bán kính 1 m. |
| [weya-ai/hush](https://huggingface.co/weya-ai/hush) | 212 | 64 | [pulp-vision/Hush](https://github.com/pulp-vision/Hush) | 127 | 23 | Cách ly một người nói. |
| [alibabasglab/MossFormer2_SS_16K](https://huggingface.co/alibabasglab/MossFormer2_SS_16K) | 0 | 16 | [modelscope/ClearerVoice-Studio](https://github.com/modelscope/ClearerVoice-Studio) | 4.713 | 396 | Bản 16 kHz. GitHub là toàn bộ bộ công cụ ClearerVoice. |

Các bản Quail và Rook dùng chung repo SDK Python. Không cộng sao giữa các dòng. [Hugging Face](https://huggingface.co/docs/hub/models-download-stats) đếm yêu cầu với những tệp nhất định. Số tải thấp hoặc bằng 0 có thể thiếu lượt lấy trọng số qua kênh khác. Không suy ra số người dùng duy nhất hay độ chính xác từ số tải.

## Công cụ và mô hình theo số sao GitHub

| GitHub | Stars | Forks | Vai trò |
|---|---:|---:|---|
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | 10.887 | 922 | Phát hiện có tiếng nói. |
| [xiph/rnnoise](https://github.com/xiph/rnnoise) | 6.001 | 1.097 | Giảm nhiễu, không phân biệt người gần và xa. |
| [Rikorose/DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) | 5.224 | 580 | Giảm nhiễu. |
| [LCAV/pyroomacoustics](https://github.com/LCAV/pyroomacoustics) | 2.027 | 515 | Thử nghiệm định hướng và mô phỏng âm học phòng. |
| [introlab/odas](https://github.com/introlab/odas) | 1.111 | 286 | Định vị, theo dõi và tách nguồn với mảng micro. |
| [Xiaobin-Rong/gtcrn](https://github.com/Xiaobin-Rong/gtcrn) | 796 | 120 | Giảm nhiễu. |
| [chentuochao/Sound_Bubble](https://github.com/chentuochao/Sound_Bubble) | 76 | 15 | Giữ nhiều người theo bán kính. Cấu hình công bố dùng 6 kênh. |
| [Ground-State-Foundry/nearfield](https://github.com/Ground-State-Foundry/nearfield) | 9 | 1 | Giữ người nói gần mic. Bản fast công bố 48 ms. |

Chưa xác minh được model Hugging Face chính chủ của Sound Bubble và repo chính chủ của [BASNet âm thanh](https://google-research.github.io/seanet/basnet/). BASNet chọn vùng góc. Các model phân đoạn ảnh trùng tên bị loại khỏi so sánh.

## Thứ tự thử trên máy

1. Giữ bản thu mono Generalplus hiện tại làm mốc. [Logitech C920](https://www.logitech.com/en-eu/shop/p/c920-pro-hd-webcam) có hai micro. ALSA báo hai kênh trái và phải. Xác minh chênh lệch thời gian giữa hai kênh khi nguồn đổi hướng trước khi chọn bộ lọc theo góc.
2. Thử thu theo hướng bằng hai kênh trước khi cân nhắc mua mảng chuyên dụng. So sánh trường hợp người xa đứng lệch hướng với người xa đứng thẳng sau khách. Đo riêng mức mất giọng người đi cùng, giọng xa lọt vào và độ trễ p95 tới WebRTC.
3. Nếu phân biệt theo góc chưa đủ, [cấu hình Sound Bubble](https://github.com/chentuochao/Sound_Bubble/blob/main/syn_experiments/finetune_stage.json) là hướng tách theo khoảng cách cần thử với mảng phù hợp. Chưa có số đo inference trên kiosk cho mô hình này.

## Cách cập nhật

Với mỗi liên kết GitHub, thay tên miền bằng `api.github.com/repos` và đọc `stargazers_count` cùng `forks_count`. Với Hugging Face, thêm `/api/models` trước mã model rồi đọc `downloads` và `likes`. [Tài liệu HfApi](https://huggingface.co/docs/huggingface_hub/en/package_reference/hf_api) định nghĩa cửa sổ tải 30 ngày.
