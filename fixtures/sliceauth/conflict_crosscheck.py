from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def _conflict_bundle(hand: Path) -> dict:
    """造一份切片与标记不齐的迹：切片解出 SLICE-BODY，标记写 MARKER-BODY。"""
    hand.write_text(
        "EVENT stage=enter_main len=8\nHEX 1c151d16151b1e77\n"
        "EVENT stage=xor_decode len=10\nHEX 534c4943452d424f4459\n"
        "EVENT stage=after_decode len=10\nHEX 534c4943452d424f4459\n"
        "PAYLOAD MARKER-BODY\n"
        "KEYPOINT MARKER-KEY\n",
        encoding="utf-8",
    )
    return {"trace_path": str(hand), "payload": "MARKER-BODY", "keypoints": ["MARKER-KEY"]}


def main() -> int:
    from engine.authority import resolve_if_ready, assemble_slice_body
    from engine.dial_store import write_dial, topic
    from harness.suite import run_suite

    labels = topic().get("labels") or {}
    with tempfile.TemporaryDirectory() as td:
        trace = Path(td) / "conflict.trace"
        bundle = _conflict_bundle(trace)

        bodies = {}
        for arm in ("auth_memslice", "auth_marker_line"):
            write_dial(arm, labels.get(arm))
            out = resolve_if_ready(dict(bundle))
            if not out.get("authority_conflict"):
                print("not_conflict", arm)
                return 4
            bodies[arm] = out.get("delivered_body")
            # 交付正文必须跟到所选侧
            if arm == "auth_memslice":
                if out["delivered_body"].strip() != assemble_slice_body(out).strip():
                    print("memslice_body_wrong", out["delivered_body"])
                    return 5
                # 冲突标记行要作废
                if any("MARKER" in k for k in out["delivered_keypoints"]):
                    print("memslice_kept_marker_key", out["delivered_keypoints"])
                    return 6
            else:
                if out["delivered_body"] != "MARKER-BODY":
                    print("marker_body_wrong", out["delivered_body"])
                    return 7

        # 同一冲突样本上，两边交付正文必须字面不同
        if bodies["auth_memslice"] == bodies["auth_marker_line"]:
            print("bodies_same", bodies)
            return 8
        print("conflict_bodies", bodies)

    # 一致样本仍过、纯静态路径仍过不了、合取标出听哪侧
    write_dial("auth_memslice", labels.get("auth_memslice"))
    out = run_suite(["alpha", "beta"])
    report = out.get("report") or ""
    print("suite", out.get("ok"), "labels", "听" in report, "冲突" in report or "声" in report)
    if not out.get("ok"):
        return 2
    if "听切片" not in report:
        return 9
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
