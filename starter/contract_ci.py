from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    for field in sorted(old.keys() & new.keys()):
        col_old, col_new = old[field], new[field]
        t_old, t_new = logical_type(col_old), logical_type(col_new)
        if t_old != t_new:
            classification = "COMPATIBLE" if (t_old, t_new) == ("int", "bigint") else "BREAKING"
            changes.append(Change(field, "TYPE", classification, t_old, t_new))
        r_old, r_new = bool(col_old.get("required", False)), bool(col_new.get("required", False))
        if r_old != r_new:
            classification = "BREAKING" if r_new else "COMPATIBLE"
            changes.append(Change(field, "REQUIRED", classification, r_old, r_new))
        e_old, e_new = enum(col_old), enum(col_new)
        s_old = None if e_old is None else set(e_old)
        s_new = None if e_new is None else set(e_new)
        if s_old != s_new:
            compatible = s_new is None or (s_old is not None and s_old <= s_new)
            changes.append(Change(field, "ENUM", "COMPATIBLE" if compatible else "BREAKING", e_old, e_new))
        d_old, d_new = col_old.get("description"), col_new.get("description")
        if d_old != d_new:
            changes.append(Change(field, "DESCRIPTION", "COMPATIBLE", d_old, d_new))
        c_old, c_new = col_old.get("classification"), col_new.get("classification")
        if c_old != c_new:
            changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE", c_old, c_new))
    pk_old, pk_new = contract_primary_key(base), contract_primary_key(proposed)
    if pk_old != pk_new:
        changes.append(Change("primary_key", "PRIMARY_KEY", "BREAKING", pk_old, pk_new))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(item.classification == "BREAKING" for item in changes):
        return "major"
    if any(item.kind != "DESCRIPTION" for item in changes):
        return "minor"
    return "patch"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    bump = required_bump(changes)
    v_old, v_new = version(base), version(proposed)
    is_major = v_new[0] > v_old[0]
    if bump == "major" and not is_major:
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    if bump == "major":
        bumped = is_major
    elif bump == "minor":
        bumped = is_major or (v_new[0] == v_old[0] and v_new[1] > v_old[1])
    else:
        bumped = v_new > v_old
    if not bumped:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)
    if is_major:
        approved = {
            item.consumer_id
            for item in trusted_approvals
            if item.to_version == proposed.document["version"] and item.candidate_sha256 == proposed.sha256
        }
        if not ownership.required_consumers <= approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)
    if not fixture_valid(proposed, rows, migration if is_major else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    return CiResult("PASS", "MIGRATION_VERIFIED" if is_major else "COMPATIBLE_CHANGE", "PASS", changes)
