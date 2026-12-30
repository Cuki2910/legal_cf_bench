# Challenger LLM nhỏ — protocol

Trạng thái: đây là protocol viết trước khi chạy. Bản chạy cuối dùng bộ hồ sơ thật thay cho V2: 11 luật, mỗi luật một ca yes và một ca no, 3 loại, mỗi ô 1 thử thách, tổng 66 (xem `FINAL_PLAN.md`). Có một người đọc.

## Câu hỏi đề xuất (chưa chốt)

1. Một LLM được yêu cầu sửa đúng một tình tiết tạo ra thử thách hợp lệ với tỷ lệ bao nhiêu, theo người đọc mù?
2. Trên các thử thách đã được chấp nhận, model QA trả lời đúng cả ca gốc lẫn ca đã sửa với tỷ lệ bao nhiêu?

Phạm vi: luật tổng hợp cho sẵn trong prompt, tiếng Anh. Không phải luật thật, không đo "true reasoning", không claim novelty.

## Thiết kế

- Đầu vào: ca gốc V2 (mỗi schema 3 ca: yes / no / undetermined) và đáp án gốc. Challenger được cho biết đáp án gốc.
- Ba loại: `flip` (đáp án phải đổi), `near` (sửa sát ngưỡng, đáp án giữ), `irrelevant` (thêm tình tiết ngoài luật, đáp án giữ).
- Mỗi ô schema × ca gốc × loại: một lần gọi, xin 2 thử thách. Tập test: 4 × 3 × 3 = 36 lần gọi, tối đa 72 thử thách cho mỗi model.
- Prompt chỉ được chỉnh trên dev. Đóng băng trước khi chạy test.

## Hai lớp kiểm tra

1. **Hình thức (tự động):** đúng JSON, đúng một tình tiết, không sửa bối cảnh cố định, không nêu kết luận, không trùng. Lớp này không xét đúng sai về nghĩa.
2. **Nghĩa (người đọc mù):** đáp án, có chạm điều kiện của luật không, có mâu thuẫn không, có thực tế không. Người đọc không thấy loại thử thách và đáp án Challenger tự nhận. Có hai người thì phải khớp mọi mục mới được nhận.

Đáp án Challenger tự nhận chỉ là claim. Không LLM nào quyết định gold.

## Chỉ số cố định trước khi chạy

- `form_ok`, `valid`: mẫu số là mọi thử thách đã yêu cầu, kể cả phần thiếu hoặc bị loại.
- `claim_correct`: đáp án Challenger tự nhận khớp đáp án người đọc.
- QA: headline là `pair_correct`; `target_accuracy` là số phụ. CI bootstrap theo schema.

## Giới hạn

- Chỉ 4 schema test nên CI rộng, không xếp hạng model.
- QA chỉ được đo trên thử thách đã lọc, nên có thiên lệch chọn mẫu.
- Nếu cùng một model vừa là Challenger vừa là QA thì phải báo riêng.
- Một người đọc thì không có độ đồng thuận; phải ghi rõ.
- `mock:good` lấy câu từ template V2, chỉ chứng minh pipeline chạy.

## Lệnh

```sh
python3 -m lcb.review sheet
python3 -m lcb.review score FILE [FILE2]
# Sau khi duyệt V2 và mở manifest:
python3 -m lcb.challenger generate --model MODEL --split dev --out data/challenger/TEN_RUN
python3 -m lcb.challenger sheet --out data/challenger/TEN_RUN
python3 -m lcb.challenger judge --out data/challenger/TEN_RUN --review FILE [FILE2]
python3 -m lcb.challenger evaluate --out data/challenger/TEN_RUN --model MODEL_QA
python3 -m lcb.challenger report --out data/challenger/TEN_RUN
```
