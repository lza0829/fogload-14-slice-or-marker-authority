"""内存切片：展示动态迹里各阶段十六进制片，便于对照解码过程。

高亮一律取裁决账本的 ``highlight``（与荷载还原页的对外正文同源）；
冲突时若听的是标记行，切片只作对照，不得把切片当成对外正文。
"""

from __future__ import annotations

from pathlib import Path

from engine.catalog import get_sample
from engine.dynamic_trace import run_dynamic
from engine.present import lines_of, table, view


def _ensure_resolved(dyn: dict) -> dict:
    if dyn.get("policy_applied") or dyn.get("authority"):
        return dyn
    from engine.authority import resolve_if_ready

    return resolve_if_ready(dyn)


def slices_for(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    dyn = _ensure_resolved(dynamic if dynamic is not None else run_dynamic(sample_id))
    trace_path = dyn.get("trace_path")
    rows = []
    if trace_path and Path(trace_path).is_file():
        stage = "-"
        for line in Path(trace_path).read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("EVENT "):
                # EVENT stage=xxx len=n
                parts = dict(
                    p.split("=", 1) for p in line[6:].split() if "=" in p
                )
                stage = parts.get("stage", stage)
            elif line.startswith("HEX "):
                hx = line[4:].strip()
                preview = " ".join(hx[i : i + 2] for i in range(0, min(len(hx), 32), 2))
                if len(hx) > 32:
                    preview += " …"
                rows.append([stage, str(len(hx) // 2), preview])

    body = dyn.get("delivered_body", dyn.get("highlight")) or ""
    applied = bool(dyn.get("policy_applied"))
    label = dyn.get("authority_label") or dyn.get("authority") or "未裁决"
    conflict = bool(dyn.get("authority_conflict"))
    # 高亮与还原页对外正文必须是同一份字
    highlight = body

    summary = f"{meta['name']} 共整理 {len(rows)} 片内存摘录；对外正文听{label}"
    out = view(
        "内存切片",
        summary,
        lines=lines_of(
            "切片来自动态转储，按阶段顺序排列。",
            f"运行编号 {dyn.get('run_id') or '-'}",
            f"高亮正文（{label}）：{highlight or '（空）'}",
            *(
                ["切片与标记冲突：此处切片仅作对照，不得用作对外正文。"]
                if conflict and dyn.get("authority") == "auth_marker_line"
                else []
            ),
        ),
        table_data=table(["阶段", "字节数", "十六进制摘录"], rows or [["（无）", "0", "-"]]),
    )
    out["sample_id"] = sample_id
    out["slice_count"] = len(rows)
    out["highlight"] = highlight
    out["policy_applied"] = applied
    out["active_arm"] = dyn.get("authority")
    out["authority_label"] = label
    out["authority_conflict"] = conflict
    return out
