import great_expectations as gx
import pandas as pd

from lib.db import STATUSES


def check(rows):
    """Nhận các hàng mẫu trong phạm vi Q03–Q05.
    Trả success boolean của GX Checkpoint.
    Xét cả số tiền sai kiểu và khóa ghép.
    Hai hàng trùng một khóa tạo 1 nhóm lỗi.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch3 s20–s31.
    """
    records = []
    for row in rows:
        cid = row.get("customer_id")
        amount = row.get("amount_vnd")
        is_int = type(amount) is int and -(2**63) <= amount < 2**63
        records.append({
            "order_id": row.get("order_id"),
            "source_seq": row.get("source_seq"),
            "customer_id": cid,
            "status": row.get("status"),
            "_customer_trimmed": cid.strip() if isinstance(cid, str) else None,
            "_amount_is_int": is_int,
            "_amount_num": amount if is_int else None,
        })
    df = pd.DataFrame(
        records,
        columns=[
            "order_id",
            "source_seq",
            "customer_id",
            "status",
            "_customer_trimmed",
            "_amount_is_int",
            "_amount_num",
        ],
    )
    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas(name="orders_pandas")
    asset = source.add_dataframe_asset(name="orders_scope")
    batch_def = asset.add_batch_definition_whole_dataframe(name="orders_batch")
    suite = context.suites.add(
        gx.ExpectationSuite(
            name="orders_q03_q05",
            expectations=[
                gx.expectations.ExpectColumnValuesToNotBeNull(column="_customer_trimmed"),
                gx.expectations.ExpectColumnValuesToMatchRegex(column="_customer_trimmed", regex=r"\S"),
                gx.expectations.ExpectColumnValuesToBeInSet(column="_amount_is_int", value_set=[True]),
                gx.expectations.ExpectColumnValuesToBeBetween(column="_amount_num", min_value=0),
                gx.expectations.ExpectColumnValuesToNotBeNull(column="status"),
                gx.expectations.ExpectColumnValuesToBeInSet(column="status", value_set=list(STATUSES)),
                gx.expectations.ExpectCompoundColumnsToBeUnique(column_list=["order_id", "source_seq"]),
            ],
        )
    )
    validation = context.validation_definitions.add(
        gx.ValidationDefinition(name="orders_validation", data=batch_def, suite=suite)
    )
    checkpoint = context.checkpoints.add(
        gx.Checkpoint(name="orders_checkpoint", validation_definitions=[validation])
    )
    result = checkpoint.run(batch_parameters={"dataframe": df})
    return bool(result.success)
