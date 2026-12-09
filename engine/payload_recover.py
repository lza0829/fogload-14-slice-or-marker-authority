"""荷载还原：从动态迹拼出正文，并与期望对读。

落账口径来自 ``engine.authority``：正文与关键点一律取 ``delivered_body`` /
``delivered_keypoints``，与动态调试迹页共用同一份裁决，不各说各话。
"""

from __future__ import annotations

from engine.catalog import get_sample, load_expected
from engine.dynamic_trace import run_dynamic
from engine.present import lines_of, table, view


def _ensure_resolved(dyn: dict) -> dict:
    """传入的迹若还未落账，则按当前拨盘裁决一次。"""
    if dyn.get("policy_applied") or dyn.get("authority"):
        return dyn
    from engine.authority import resolve_if_ready

    return resolve_if_ready(dyn)


def recover(sample_id: str, dynamic: dict | None = None) -> dict:
    meta = get_sample(sample_id)
    expected = load_expected(sample_id)
    dyn = _ensure_resolved(dynamic if dynamic is not None else run_dynamic(sample_id))
    got = (dyn.get("delivered_body") or dyn.get("payload") or "").strip()
    want = (expected.get("payload_text") or "").strip()
    match = bool(got) and got == want
    applied = bool(dyn.get("policy_applied"))
    arm = dyn.get("authority")
    label = dyn.get("authority_label") or arm
    conflict = bool(dyn.get("authority_conflict"))

    source = f"来源：{label}" if applied else "来源：动态调试迹（未裁决）"
    summary = (
        f"{meta['name']} 荷载还原{'一致' if match else '不一致'}；"
        f"得到长度 {len(got)}，期望长度 {len(want)}"
    )
    out = view(
        "荷载还原",
        summary,
        lines=lines_of(
            f"还原正文：{got or '（空）'}",
            f"期望正文：{want or '（空）'}",
            source,
            *(f"撞车时作废的标记：{'、'.join(dyn.get('discarded_markers') or [])}" if conflict else []),
        ),
        table_data=table(
            ["项", "内容"],
            [
                ["样本", meta["name"]],
                ["是否一致", "是" if match else "否"],
                ["听哪一侧", label if applied else "未裁决"],
                ["切片与标记", "冲突" if conflict else "一致"],
                ["动态阶段数", str(len(dyn.get("events") or []))],
            ],
        ),
    )
    out.update(
        {
            "ok": match,
            "sample_id": sample_id,
            "got": got,
            "want": want,
            "dynamic": dyn,
            "policy_applied": applied,
            "active_arm": arm,
            "authority_label": label,
            "authority_conflict": conflict,
        }
    )
    return out
