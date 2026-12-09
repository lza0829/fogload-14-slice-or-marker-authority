"""多目标合取套件。

每份样本除静态必失败 / 荷载还原 / 关键点外，还必须在动态迹页与还原页对外
正文一致（同一份账本）。冲突样本要标出听的是切片还是标记，并核对交付正文
确实随拨盘跟到所选的那一侧。
"""

from __future__ import annotations

from typing import List

from engine.authority import assemble_slice_body
from engine.catalog import SAMPLES
from engine.dynamic_trace import run_dynamic
from engine.keypoint import compare_keypoints
from engine.payload_recover import recover
from engine.present import lines_of, table, view
from engine.static_scan import scan_sample


def _label_of(bundle: dict) -> str:
    if bundle.get("authority"):
        return "切片" if bundle["authority"] == "auth_memslice" else "标记"
    return "未裁决"


def run_suite(sample_ids: List[str] | None = None) -> dict:
    ids = sample_ids or [s["id"] for s in SAMPLES]
    rows = []
    all_ok = True
    details = []

    for sid in ids:
        static = scan_sample(sid)
        dyn = run_dynamic(sid)
        rec = recover(sid, dynamic=dyn)
        keys = compare_keypoints(sid, dynamic=dyn)

        static_ok = bool(static.get("static_failed"))  # 失败才算这项过
        rec_ok = bool(rec.get("ok"))
        key_ok = bool(keys.get("ok"))
        dyn_ok = bool(dyn.get("ok"))

        # 迹页高亮与还原页对外正文必须字面一致；不一致整笔错
        page_body = dyn.get("delivered_body") or ""
        rec_body = rec.get("got") or ""
        pages_agree = page_body == rec_body

        # 冲突样本：交付正文要跟到所选那一侧，不能两边都说同一句话
        arm = dyn.get("authority")
        conflict = bool(dyn.get("authority_conflict"))
        if conflict and arm == "auth_memslice":
            side_ok = page_body.strip() == assemble_slice_body(dyn).strip()
        elif conflict and arm == "auth_marker_line":
            side_ok = page_body == (dyn.get("marker_payload") or "")
        else:
            side_ok = True

        sample_ok = static_ok and rec_ok and key_ok and dyn_ok and pages_agree and side_ok
        all_ok = all_ok and sample_ok
        rows.append(
            [
                sid,
                "过" if static_ok else "否",
                "过" if rec_ok else "否",
                "过" if key_ok else "否",
                _label_of(dyn) + ("/冲突" if conflict else "/一致"),
                "过" if pages_agree else "否",
                "过" if side_ok else "否",
                "过" if sample_ok else "否",
            ]
        )
        details.append(
            f"{sid}：静态失败面={'是' if static_ok else '否'}；"
            f"还原={'齐' if rec_ok else '不齐'}；关键点={'齐' if key_ok else '缺'}；"
            f"听{_label_of(dyn)}；迹页/还原页正文={'一致' if pages_agree else '打架'}"
        )

    ready, reason = _ready()
    all_ok = all_ok and ready

    report_lines = [
        "抽取合取报告",
        f"总评：{'通过' if all_ok else '未通过'}",
        *details,
        "裁决面：" + ("就绪" if ready else "未就绪") + "（" + reason + "）",
        "说明：迹页高亮与还原页对外正文打架即整笔错；纯静态路径不得通过。",
    ]
    out = view(
        "抽取合取",
        f"覆盖 {len(ids)} 份样本，总评{'通过' if all_ok else '未通过'}",
        lines=lines_of(*report_lines),
        table_data=table(
            ["样本", "静态必失败", "荷载还原", "关键点", "听哪侧", "页面对齐", "侧向一致", "样本总评"],
            rows,
        ),
    )
    out.update({"ok": all_ok, "report": "\n".join(report_lines), "sample_ids": ids, "policy_ready": ready, "policy_reason": reason})
    return out


def _ready() -> tuple[bool, str]:
    from engine.policy_runtime import surface_ready

    return surface_ready()
