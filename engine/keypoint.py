"""关键点对读：动态出现的标志串是否覆盖期望集合。

关键点一律取裁决账本的 ``delivered_keypoints``，与正文同源；
与切片冲突、被作废的标记关键点不算命中，也不得改正文。
"""

from __future__ import annotations

from engine.catalog import get_sample, load_expected
from engine.dynamic_trace import run_dynamic
from engine.present import lines_of, table, view


def _ensure_resolved(dyn: dict) -> dict:
    if dyn.get("policy_applied") or dyn.get("authority"):
        return dyn
    from engine.authority import resolve_if_ready

    return resolve_if_ready(dyn)


def compare_keypoints(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    expected = load_expected(sample_id)
    want = list(expected.get("keypoints") or [])
    dyn = _ensure_resolved(dynamic if dynamic is not None else run_dynamic(sample_id))
    got = list(dyn.get("delivered_keypoints") or [])
    applied = bool(dyn.get("policy_applied"))
    label = dyn.get("authority_label") or dyn.get("authority") or "未裁决"
    conflict = bool(dyn.get("authority_conflict"))
    missing = [k for k in want if k not in got]
    extra = [k for k in got if k not in want]
    ok = not missing and bool(applied)

    rows = []
    for k in want:
        if k in got:
            rows.append([k, "命中"])
        elif any(k in d for d in (dyn.get("discarded_markers") or [])):
            rows.append([k, "冲突作废"])
        else:
            rows.append([k, "缺失"])
    for k in extra:
        rows.append([k, "多余"])

    summary = (
        f"{meta['name']} 关键点对读：期望 {len(want)}，命中 {len(want) - len(missing)}，"
        f"缺失 {len(missing)}，多余 {len(extra)}；听{label}"
    )
    out = view(
        "关键点对读",
        summary,
        lines=lines_of(
            f"缺失：{'、'.join(missing) if missing else '无'}",
            f"多余：{'、'.join(extra) if extra else '无'}",
            *(f"冲突作废：{'、'.join(dyn.get('discarded_markers') or [])}" if conflict else []),
        ),
        table_data=table(["关键点", "结果"], rows or [["（无）", "-"]]),
    )
    out.update(
        {
            "ok": ok,
            "sample_id": sample_id,
            "missing": missing,
            "got": got,
            "policy_applied": applied,
            "active_arm": dyn.get("authority"),
            "authority_label": label,
            "authority_conflict": conflict,
        }
    )
    return out
