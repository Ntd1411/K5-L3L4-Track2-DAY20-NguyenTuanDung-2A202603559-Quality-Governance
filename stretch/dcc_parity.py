import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import duckdb
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.harness import ci_matrix
from lib.io import read_jsonl, read_yaml, write_json
from lib.paths import CONTRACTS, FIXTURES, RESULTS, ROOT, SCHEMAS


def _dcc_command():
    direct = shutil.which("datacontract")
    if direct:
        return [direct]
    uv_bin = shutil.which("uv")
    if uv_bin:
        try:
            ver = subprocess.run([uv_bin, "--version"], capture_output=True, text=True, check=False).stdout
            if "0.13.10" in ver:
                return [
                    uv_bin, "tool", "run", "--python", "3.12",
                    "--from", "datacontract-cli[duckdb]==1.2.12", "datacontract",
                ]
        except OSError:
            pass
    uvx_bin = shutil.which("uvx")
    if uvx_bin:
        return [
            uvx_bin, "--no-config", "uv==0.13.10", "tool", "run", "--python", "3.12",
            "--from", "datacontract-cli[duckdb]==1.2.12", "datacontract",
        ]
    raise RuntimeError("Thiếu datacontract-cli (datacontract hoặc uv)")


def _build_duckdb(db_path: Path, rows: list[dict]):
    con = duckdb.connect(str(db_path), config={"storage_compatibility_version": "v1.4.0"})
    try:
        con.execute(
            "CREATE TABLE orders ("
            "order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR, "
            "amount_vnd INTEGER, currency VARCHAR)"
        )
        for row in rows:
            con.execute(
                "INSERT INTO orders VALUES (?, ?, ?, ?, ?)",
                [
                    row["order_id"],
                    row["customer_id"],
                    row["order_status"],
                    row["amount_vnd"],
                    row["currency"],
                ],
            )
    finally:
        con.close()


def run(out):
    """Nhận thư mục đích cho JUnit và JSON parity.
    Trả danh sách kết quả DCC và core theo ca, đồng thời ghi out/dcc_parity.json dạng
    {"cases": [{"case", "core", "breaking_exit", "ci_exit", ...}], "explanation": "..."}.
    Báo lỗi rõ nếu thiếu CLI. Ghi kết quả CLI kể cả khi phát hiện breaking.
    Ghi 3 ca đối chiếu cho 1 minor và 2 major.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s38–s44.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dcc = _dcc_command()
    base_contract = CONTRACTS / "orders.odcs.yaml"
    rows = read_jsonl(FIXTURES / "cp3/orders_v2.jsonl")
    case_files = {
        "minor_rename": FIXTURES / "cp3/minor_rename.odcs.yaml",
        "major_unapproved": FIXTURES / "cp3/major.odcs.yaml",
        "major_approved": FIXTURES / "cp3/major.odcs.yaml",
    }
    cases = []
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        core_results = ci_matrix(tmp / "core")
        db_path = tmp / "orders_v2.duckdb"
        _build_duckdb(db_path, rows)
        for name in ("minor_rename", "major_unapproved", "major_approved"):
            candidate = case_files[name]
            breaking_proc = subprocess.run(
                [*dcc, "breaking", str(base_contract), str(candidate)],
                capture_output=True,
                text=True,
                check=False,
            )
            doc = read_yaml(candidate)
            doc["servers"] = [{"server": "lab", "type": "duckdb", "database": str(db_path)}]
            ci_contract = tmp / f"{name}.odcs.yaml"
            ci_contract.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
            junit_path = out / f"{name}.junit.xml"
            ci_proc = subprocess.run(
                [
                    *dcc, "ci", "--server", "lab",
                    "--output-format", "junit",
                    "--output", str(junit_path),
                    str(ci_contract),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            core = core_results[name]
            cases.append({
                "case": name,
                "core": core.decision,
                "core_reason": core.reason,
                "breaking_exit": breaking_proc.returncode,
                "ci_exit": ci_proc.returncode,
                "junit": junit_path.name,
            })
    payload = {
        "cases": cases,
        "explanation": (
            "datacontract-cli kiểm tra tương thích cấu trúc giữa hai file (breaking trả 1 khi đổi "
            "status sang order_status) và kiểm tra dữ liệu thực tế khớp schema candidate (ci trả 0 "
            "ở cả ba ca với dữ liệu orders_v2). Ngược lại, cổng core CP3 còn kiểm tra quy tắc semver "
            "(chặn minor_rename vì chưa tăng major) và phê duyệt consumer gắn SHA-256 candidate "
            "(chặn major_unapproved dù dữ liệu khớp schema)."
        ),
    }
    write_json(out / "dcc_parity.json", payload)
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Chạy so chéo datacontract-cli")
    parser.add_argument("--out", type=Path, default=RESULTS / "stretch")
    run(parser.parse_args().out)
