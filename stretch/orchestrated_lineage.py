"""S11: lineage cấp orchestrator. Mô phỏng sự kiện mà provider OpenLineage của Airflow 3 phát ra.

Một DAG run có job tên dag_id, jobType DAG. Mỗi task có job tên "{dag_id}.{task_id}", jobType TASK,
và facet parent trỏ về DAG run (root cũng là DAG run). Nhờ đó Marquez/DataHub nối task với DAG.
Hằng số và hàm kiểm nằm ở stretch/ol_facets.py; runId dùng lib.clock.run_id(batch, job).
"""


from datetime import timedelta

from lib.clock import parse_utc, run_id, utc
from lib.runevent import RUN_SCHEMA
from stretch.ol_facets import JOB_TYPE_SCHEMA, NAMESPACE, PARENT_SCHEMA, PRODUCER


def _job_type_facet(kind: str) -> dict:
    return {
        "_producer": PRODUCER,
        "_schemaURL": JOB_TYPE_SCHEMA,
        "processingType": "BATCH",
        "integration": "AIRFLOW",
        "jobType": kind,
    }


def _datasets(names: list[str]) -> list[dict]:
    return [{"namespace": NAMESPACE, "name": name, "facets": {}} for name in names]


def _event(event_type: str, event_time: str, job_name: str, run_uuid: str,
           job_type: str, *, parent: dict | None = None,
           inputs: list[str] | None = None, outputs: list[str] | None = None) -> dict:
    run_facets = {"parent": parent} if parent is not None else {}
    return {
        "eventType": event_type,
        "eventTime": event_time,
        "producer": PRODUCER,
        "schemaURL": RUN_SCHEMA + "#/$defs/RunEvent",
        "run": {"runId": run_uuid, "facets": run_facets},
        "job": {"namespace": NAMESPACE, "name": job_name, "facets": {"jobType": _job_type_facet(job_type)}},
        "inputs": _datasets(inputs or []),
        "outputs": _datasets(outputs or []),
    }


def dag_run_events(dag_id: str, logical_date: str, tasks: list, failed_task: str | None = None) -> list:
    """Nhận dag_id, logical_date UTC dạng "...Z", danh sách task theo thứ tự chạy
    [{"task_id", "inputs": [tên dataset], "outputs": [tên dataset]}] và task lỗi (nếu có).
    Trả danh sách RunEvent 2-0-2 theo thứ tự thời gian:
    DAG START, rồi mỗi task START và COMPLETE (task lỗi phát FAIL, các task sau không chạy),
    cuối cùng DAG COMPLETE hoặc FAIL.

    Quy ước:
    - batch = "{dag_id}/{logical_date}"; runId = run_id(batch, tên job).
    - eventTime = logical_date + i giây, i là chỉ số sự kiện trong danh sách (0, 1, 2, ...).
    - job.facets.jobType: processingType "BATCH", integration "AIRFLOW", jobType "DAG" hoặc "TASK".
    - Sự kiện task có run.facets.parent: run.runId và job của DAG, root cũng trỏ về DAG run.
    - Dataset dùng namespace NAMESPACE, facets rỗng. Sự kiện DAG không có inputs/outputs.
    Mọi facet có _producer = PRODUCER và _schemaURL đúng phiên bản. validate_full phải qua.

    Khi bị kẹt, xem docs/STRETCH.md mục S11 và tài liệu Airflow OpenLineage "Job hierarchy".
    """
    base_dt = parse_utc(logical_date)
    batch = f"{dag_id}/{logical_date}"
    dag_run_id = run_id(batch, dag_id)
    parent_facet = {
        "_producer": PRODUCER,
        "_schemaURL": PARENT_SCHEMA,
        "run": {"runId": dag_run_id},
        "job": {"namespace": NAMESPACE, "name": dag_id},
        "root": {
            "run": {"runId": dag_run_id},
            "job": {"namespace": NAMESPACE, "name": dag_id},
        },
    }
    events: list[dict] = []

    def next_time() -> str:
        return utc(base_dt + timedelta(seconds=len(events)))

    events.append(_event("START", next_time(), dag_id, dag_run_id, "DAG"))
    dag_failed = False
    for task in tasks:
        task_job = f"{dag_id}.{task['task_id']}"
        task_run_id = run_id(batch, task_job)
        inputs = task.get("inputs", [])
        outputs = task.get("outputs", [])
        events.append(_event("START", next_time(), task_job, task_run_id, "TASK", parent=parent_facet, inputs=inputs))
        if task["task_id"] == failed_task:
            events.append(_event("FAIL", next_time(), task_job, task_run_id, "TASK", parent=parent_facet, inputs=inputs))
            dag_failed = True
            break
        events.append(
            _event(
                "COMPLETE",
                next_time(),
                task_job,
                task_run_id,
                "TASK",
                parent=parent_facet,
                inputs=inputs,
                outputs=outputs,
            )
        )
    events.append(_event("FAIL" if dag_failed else "COMPLETE", next_time(), dag_id, dag_run_id, "DAG"))
    return events


def derive_task_graph(events: list) -> list:
    """Nhận danh sách sự kiện do dag_run_events tạo.
    Chỉ xét sự kiện COMPLETE của task (có facet parent). Một cạnh nối task A → task B khi một output
    của A là input của B và cả hai cùng DAG run. Trả [{"upstream", "downstream", "dataset"}]
    với upstream/downstream là tên job, sắp theo (upstream, downstream, dataset).
    """
    completed_tasks = [
        ev for ev in events
        if ev.get("eventType") == "COMPLETE" and "parent" in ev.get("run", {}).get("facets", {})
    ]
    edges: set[tuple[str, str, str]] = set()
    for upstream in completed_tasks:
        up_parent = upstream["run"]["facets"]["parent"]["run"]["runId"]
        up_outputs = {ds["name"] for ds in upstream.get("outputs", [])}
        for downstream in completed_tasks:
            if upstream is downstream:
                continue
            down_parent = downstream["run"]["facets"]["parent"]["run"]["runId"]
            if up_parent != down_parent:
                continue
            down_inputs = {ds["name"] for ds in downstream.get("inputs", [])}
            for ds_name in up_outputs & down_inputs:
                edges.add((upstream["job"]["name"], downstream["job"]["name"], ds_name))
    return [
        {"upstream": up, "downstream": down, "dataset": ds}
        for up, down, ds in sorted(edges)
    ]
