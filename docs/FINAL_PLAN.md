# Kế hoạch phân tích final — viết trước khi có model nào chạy trên bộ này

Dữ liệu: `real_v2` (242 câu, 243 bước quét, 11 luật) là chính; V2.1 test (117 câu, 4 luật giả định; hai câu chữ được sửa sau khi duyệt mẫu, trước khi có model nào chạy) là đối chứng. Báo riêng, không gộp.

## Câu hỏi
1. LLM trả lời đúng bao nhiêu khi áp dụng quy định cho sẵn lên hồ sơ thật?
2. Khi đổi đúng một tình tiết, model còn đúng cả ca gốc lẫn ca đã sửa bao nhiêu? Lỗi có dồn quanh mốc giới hạn không?
3. Challenger LLM tạo được thử thách hợp lệ với tỷ lệ bao nhiêu?

## Chạy
- Ba route như midterm: Sol, Luna, Haiku. Tên route chưa được xác minh độc lập. Nhiệt độ 0.
- Prompt pA và pB, mỗi prompt 2 lần lặp: 485 × 3 × 2 × 2 = 5.820 lượt; V2.1 test: 117 × 3 × 2 × 2 = 1.404 lượt.
- Challenger: Sol, mỗi luật lấy ca yes đầu tiên và ca no đầu tiên, 3 loại, 1 thử thách mỗi ô: 66 lượt. Prompt giữ nguyên như bản đã viết, không chỉnh theo kết quả.

## Số chính (pA, lần 1)
- Câu 1: độ đúng trên ca gốc.
- Câu 2: `pair_correct` cho flip, near, irrelevant; và tỷ lệ sai ở bước 0 và 1 so với các bước còn lại.
- Câu 3: `valid` trên mọi thử thách đã yêu cầu.
- pB và lần lặp 2 là kiểm tra độ ổn định, không chọn bản đẹp nhất.
- CI 95% bootstrap theo luật. Có hai cặp luật dùng chung logic nên CI có thể hẹp hơn thực tế.

## Kết quả nào cũng báo
Nếu model gần như đúng hết, kết luận là các luật này dễ khi cho sẵn trong prompt. Không thêm câu khó sau khi xem kết quả rồi trình bày như kế hoạch ban đầu.

## Kiểm đáp án
Code tính hai cách. Người đọc mù một mẫu, báo cỡ mẫu và số lỗi. Trợ lý AI cũng đã đọc 62 câu mẫu khi không xem đáp án của các câu đó, khớp 62/62; đây không thay cho người đọc. Luật nào có lỗi thì sửa cả luật và đóng băng bản mới.
