from lib.contracts import contract_columns, contract_primary_key, enum
from lib.types import Contract


def review(document: dict, orders: Contract, customers: Contract) -> list[str]:
    """Nhận document ODCS dự thảo (dict đọc từ YAML) và hai đối tượng Contract chuẩn
    (lib.contracts.load_contract), không phải dict.
    Trả danh sách mã sai lệch, mỗi mã tối đa một lần: PHONE_CLASSIFICATION (nhãn phone khác
    customers), AMOUNT_REQUIRED (required của amount_vnd khác orders), STATUS_ENUM (miền status
    khác orders), PRIMARY_KEY (khóa chính khác orders). Bản nháp không đọc được thành hợp đồng
    được ghi nhận ở run() bằng mã INVALID_DRAFT.
    So cả thuộc tính thiếu và miền enum thiếu giá trị.
    Bản nháp mock có 4 sai lệch, trong đó enum status thiếu 1 giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
    draft = Contract(document, "")
    draft_cols = contract_columns(draft)
    orders_cols = contract_columns(orders)
    customers_cols = contract_columns(customers)
    issues: list[str] = []
    if ("phone" not in draft_cols
            or draft_cols["phone"].get("classification") != customers_cols["phone"].get("classification")):
        issues.append("PHONE_CLASSIFICATION")
    if ("amount_vnd" not in draft_cols
            or bool(draft_cols["amount_vnd"].get("required", False))
            != bool(orders_cols["amount_vnd"].get("required", False))):
        issues.append("AMOUNT_REQUIRED")
    draft_status_enum = enum(draft_cols["status"]) if "status" in draft_cols else None
    orders_status_enum = enum(orders_cols["status"])
    if draft_status_enum is None or set(draft_status_enum) != set(orders_status_enum or []):
        issues.append("STATUS_ENUM")
    if contract_primary_key(draft) != contract_primary_key(orders):
        issues.append("PRIMARY_KEY")
    return issues
