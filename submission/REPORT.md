# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trong `results/quality.json` (khóa `integration`) và `results/integration.json`, số đơn vị lỗi/mẫu số và action tương ứng là Q01: 32/4054 (`FAIL`, `HOLD`), Q02: 8/2000 (`FAIL`, `HOLD`), Q03: 9/4252 (`FAIL`, `QUARANTINE`), Q04: 27/4252 (`FAIL`, `QUARANTINE`), Q05: 162/4090 (`FAIL`, `WARN`), và Q06: 60/4252 (`PASS` vì đạt ≥ 95%, nhưng `late_receipt_notice` là `WARN`). Hai rule Q05 và Q06 dùng mức `WARN` thay cho `HOLD` vì trùng lặp at-least-once được cổng Silver khử tự động (`replays: 150`) và sự kiện đến trễ nhẹ không làm sai tiền; nếu đổi sang `HOLD`, mọi lô có replay hợp lệ hoặc một bản ghi trễ > 300s sẽ bị chặn công bố dù số liệu đúng. Gold phải đối soát theo từng nhóm `(cutoff_utc, order_date_utc, region, currency)` (42 nhóm, 358.429.000 VND sau phục hồi) vì tổng toàn lô có thể che khuất lỗi bù trừ giữa các vùng, ngày hoặc cutoff. Trong `results/gate.json` (`hold.order_diffs`), ứng viên ngây thơ cộng lặp O-1042 thành 480.000 VND so với 240.000 VND ở Silver, gây `GROUP_MISMATCH` và giữ nguyên con trỏ tại `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Trong `results/quarantine.jsonl`, dòng `rule_id = Q01` với `ingest_id = orders:0:816` (`raw_ref = order_events.jsonl#L817`, mã `ACCURACY_MISMATCH`) ghi nhận đơn `O-00141` ở `source_seq = 2` có `status = "paid"`, `amount_vnd = 261500` và `currency = "VND"`. Sự kiện này vượt qua Q04 (validity) vì `261500` là số nguyên không âm và `"paid"` nằm trong miền enum hợp lệ, nhưng khi đối chiếu theo khóa `(O-00141, 2)` trong `data/integration/payments_ledger.csv` thì sổ cái ghi `amount_vnd = 261000` (lệch 500 VND). Vì vậy, validity chỉ kiểm tra kiểu dữ liệu và miền giá trị cục bộ trên từng hàng chứ không phát hiện được sai lệch nghiệp vụ so với sự thật bên ngoài. Trong hệ thống thực tế, độ chính xác (accuracy) cần nguồn đối chứng độc lập là sổ cái thanh toán (settlement/payment ledger) từ cổng thanh toán hoặc ngân hàng và bảng trạng thái giao dịch gốc tại cùng `cutoff_utc`.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Trong `results/ci/results.xml` và `results/ci/summary.json`, `minor_rename` bị `BLOCK` với reason `BREAKING_REQUIRES_MAJOR` (`SKIPPED`) vì đổi tên cột gây 2 thay đổi phá tương thích (`REMOVE` và `ADD`) nhưng chỉ tăng phiên bản `1.4.0 → 1.5.0`; `major_unapproved` bị `BLOCK` với `MISSING_CONSUMER_APPROVAL` (`SKIPPED`) vì ở `2.0.0` chưa có phê duyệt gắn SHA-256 tệp candidate; chỉ `major_approved` đạt `PASS` (`MIGRATION_VERIFIED`, `PASS`) khi đủ phê duyệt khớp digest, migration khớp và fixture `orders_v2.jsonl` đạt. Khi đổi `status` sang `order_status`, cần nâng lên phiên bản major `2.0.0`, giữ song song cả hai cột tối thiểu 30 ngày để consumer chuyển đổi và lấy phê duyệt của cả 3 consumer bắt buộc trong `contracts/ownership.yaml` (`revenue_dashboard`, `cancel_training_set`, `orders_agent`). Một dòng RACI hợp lệ từ `contracts/ownership.yaml` có đúng một A là: `orders_owner: A`, `orders_steward: R`, `platform_custodian: R`, `privacy_officer: C`, và các consumer bắt buộc là `C`. Đối chiếu S2 (`results/stretch/dcc_parity.json`): `datacontract-cli` trả `breaking_exit = 1` và `ci_exit = 0` trên cả ba ca với dữ liệu `orders_v2` vì DCC chỉ kiểm tra schema/dữ liệu tại chỗ chứ không áp chính sách semver hay kiểm tra registry phê duyệt theo SHA-256 như cổng core CP3.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Trong `results/lineage/deck/events.jsonl`, lần chạy job `normalize_orders` có `runId = 7924f02e-8cad-5692-bb04-7b3993fccb16` (mang facet `datasetVersion = "delta:14"` trên `bronze.order_events`). Theo `results/lineage/deck/impact.json`, đường dẫn lineage cấp cột tới đích là `source.orders/status` → `bronze.order_events/after.status` → `silver.orders/status` → `serving.orders_agent/order_status`. Độ phủ `2/3` ở ca deck cho biết đã quan sát được hai cạnh sau (`from_bronze` kết luận `CONFIRMED_IMPACT` cho `serving.orders_agent/order_status`), nhưng vì thiếu cạnh đầu nên từ gốc `source.orders/status` chỉ kết luận được ở mức `POSSIBLE_IMPACT`. Để nâng lên `CONFIRMED_IMPACT` với độ phủ `3/3` như trong `results/lineage/full/impact.json`, cần bổ sung cặp sự kiện `START`/`COMPLETE` của job `ingest_orders` (có trong `results/lineage/full/events.jsonl`) ghi nhận cạnh `source.orders/status → bronze.order_events/after.status`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Theo `results/audit.jsonl` và `results/access.json`, yêu cầu `req-01` (`agent_north`, đọc `orders_agent`, vùng `NORTH`) được `ALLOW` với `reason = ALLOW_REGION`, thực thi `1` truy vấn (`sql_calls["req-01"] = 1`) và trả 1 hàng (`O-1042`, `masked_email = "n***@orders.invalid"`, ghi chú che `[PHONE]`); ngược lại `req-03` (`agent_north` yêu cầu vùng `SOUTH`) bị `DENY` với `reason = REGION_DENIED`, `row_count = 0` và `sql_calls["req-03"] = 0` vì PEP không chạy SQL khi từ chối. Kết quả `results/pii.json` trên bộ kiểm định công khai đạt `precision = 1.0`, `recall = 1.0` (`tp = 78`, `fp = 0`, `fn = 0`, `errors = []`), không ghi nhận ca báo nhầm hay bỏ sót nào. Nhãn phân loại trong `contracts/customers.odcs.yaml` (`restricted` cho `full_name`, `email`, `phone`, `national_id` và `internal` cho `customer_id`) bảo vệ các cột mà regex không nhận diện được (như họ tên hoặc mã liên kết cá nhân) bằng cách chặn truy cập bảng gốc và thu hẹp projection qua view. Căn cứ Luật 91/2025/QH15 (Điều 2 khoản 1, 11; Điều 3 khoản 2–4; Điều 14) và Nghị định 356/2025/NĐ-CP (Điều 3 khoản 1, 7, 11; Điều 5; Điều 9 khoản 2; Điều 29 khoản 1) trong `docs/LEGAL_NOTES.md`, cần bảo vệ các định danh trực tiếp và `customer_id`; view `serving.orders_agent` đã loại bỏ các cột này, che email và span PII đồng thời lọc theo vùng, nhưng vẫn cần kiểm soát chặt để không suy ngược cá nhân qua `order_id` hay email che. Bảng `quarantine` chỉ nên lưu tối đa 30 ngày phục vụ đối soát/phát lại rồi xóa hủy an toàn khi hết mục đích (trừ trường hợp có legal hold được phê duyệt hoặc hồ sơ vi phạm lưu tối thiểu 5 năm sau ngày khắc phục theo Điều 29).
