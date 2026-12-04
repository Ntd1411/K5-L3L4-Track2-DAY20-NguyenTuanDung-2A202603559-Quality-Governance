import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.contracts import load_contract
from lib.io import canonical, read_jsonl, write_json, write_text
from lib.llm import draft
from lib.paths import CONTRACTS, DATA, RESULTS
from stretch.draft_review import review


def run(out):
    """Nhận thư mục results cần ghi bản nháp, đối chiếu và usage.
    Trả danh sách vấn đề từ bản nháp so với hợp đồng chuẩn.
    Xử lý YAML sai hoặc YAML bọc trong code fence. Mặc định mock.
    Mẫu tối đa 50 lần nhận cho bản nháp mock có 4 sai lệch.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
def _strip_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return stripped


def _valid_draft_shape(doc: object) -> bool:
    return (
        isinstance(doc, dict)
        and isinstance(doc.get("schema"), list)
        and bool(doc["schema"])
        and isinstance(doc["schema"][0], dict)
        and isinstance(doc["schema"][0].get("properties"), list)
    )


def run(out):
    """Nhận thư mục results cần ghi bản nháp, đối chiếu và usage.
    Trả danh sách vấn đề từ bản nháp so với hợp đồng chuẩn.
    Xử lý YAML sai hoặc YAML bọc trong code fence. Mặc định mock.
    Mẫu tối đa 50 lần nhận cho bản nháp mock có 4 sai lệch.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và B-M1 s97.
    """
    out = Path(out)
    raw = read_jsonl(DATA / "integration/order_events.jsonl")[:50]
    samples = [
        {k: v for k, v in row["after"].items() if k != "delivery_note"}
        for row in raw
        if isinstance(row, dict) and isinstance(row.get("after"), dict)
    ]
    messages = [
        {
            "role": "system",
            "content": "Draft an ODCS v3.2.0 DataContract YAML with apiVersion, kind, id, version, schema[0].properties.",
        },
        {
            "role": "user",
            "content": f"Infer ODCS v3.2.0 contract from these sanitized order samples: {canonical(samples)}",
        },
    ]
    reply = _strip_fences(draft(messages, out))
    write_text(out / "stretch/draft.odcs.yaml", reply + ("\n" if not reply.endswith("\n") else ""))
    try:
        doc = yaml.safe_load(reply)
    except yaml.YAMLError:
        doc = None
    if not _valid_draft_shape(doc):
        issues = ["INVALID_DRAFT"]
    else:
        orders = load_contract(CONTRACTS / "orders.odcs.yaml")
        customers = load_contract(CONTRACTS / "customers.odcs.yaml")
        issues = review(doc, orders, customers)
    write_json(out / "stretch/draft_review.json", {"issues": issues})
    return issues


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="So bản nháp ODCS với hợp đồng chuẩn")
    parser.add_argument("--out", type=Path, default=RESULTS)
    print("\n".join(run(parser.parse_args().out)))
