"""切片 / 标记 双轨裁决。

动态迹里同时存在两种“正文来源”：

* 内存切片：按阶段落下的 ``EVENT`` + ``HEX`` 行，运行时解码后拼出的正文。
* 标记行：样本直接写出的 ``PAYLOAD`` / ``KEYPOINT`` 行。

两者一致时沿用既有口径；冲突时只能听当前选定的那一侧：

* ``auth_memslice``：只认切片拼出的正文与从中校验出的关键点；
  与切片冲突的标记行整行作废，绝不用标记改写正文。
* ``auth_marker_line``：只认标记行给出的正文与关键点；
  切片仅作对照，冲突时绝不用切片改写正文。

裁决只落一份账本（``delivered_body`` / ``delivered_keypoints``），
动态迹页与荷载还原页都从这里取字，两边不得各说各话。
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

_DELIVERY_KEY = "delivered_body"
_MARK_BODY_KEY = "marker_payload"
_MARK_KP_KEY = "marker_keypoints"
_SLICE_BODY_KEY = "slice_body"


def _decode_hex(hx: str) -> str:
    try:
        raw = bytes.fromhex(hx.strip())
    except ValueError:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _is_clean(text: str) -> bool:
    """整片都必须是可打印 ASCII，才当作已解码的阶段正文。"""
    if not text:
        return False
    return all(0x20 <= ord(ch) <= 0x7E for ch in text)


def stage_slices(bundle: dict) -> List[Tuple[str, str]]:
    """按阶段返回 (stage, 解码文本)；不碰标记行。"""
    trace_path = bundle.get("trace_path")
    stages: List[Tuple[str, str]] = []
    if not trace_path:
        return stages
    try:
        with open(trace_path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return stages
    stage = "-"
    for line in lines:
        if line.startswith("EVENT "):
            parts = dict(p.split("=", 1) for p in line[6:].split() if "=" in p)
            stage = parts.get("stage", stage)
        elif line.startswith("HEX "):
            stages.append((stage, _decode_hex(line[4:])))
    return stages


def assemble_slice_body(bundle: dict) -> str:
    """把已解码的可打印阶段切片按阶段顺序拼成正文。

    同一内容重复落片只算一次；后到的更完整切片（如合并阶段）覆盖先前的分段。
    """
    acc = ""
    for _stage, text in stage_slices(bundle):
        if not _is_clean(text):
            continue
        if not acc:
            acc = text
        elif text == acc or text in acc:
            continue
        elif acc in text:
            acc = text
        else:
            acc += text
    return acc


def _coerce_list(value: Any) -> List[str]:
    if not value:
        return []
    return [str(v) for v in value]


def _raw_sides(bundle: dict) -> Tuple[str, List[str], str]:
    """取原始标记侧与切片侧（重复裁决时始终读原始字段）。"""
    marker_body = bundle.get(_MARK_BODY_KEY)
    if marker_body is None:
        marker_body = bundle.get("payload") or ""
    marker_kp = bundle.get(_MARK_KP_KEY)
    if marker_kp is None:
        marker_kp = bundle.get("keypoints") or []
    slice_body = bundle.get(_SLICE_BODY_KEY)
    if slice_body is None:
        slice_body = assemble_slice_body(bundle)
    return str(marker_body), _coerce_list(marker_kp), str(slice_body)


def resolve_bundle(bundle: dict, arm: str, label: str | None = None) -> dict:
    """按指定裁决落账；返回新字典，不改动入参。"""
    out: Dict[str, Any] = dict(bundle)
    marker_body, marker_kp, slice_body = _raw_sides(bundle)

    marker_body_s = marker_body.strip()
    slice_body_s = slice_body.strip()
    body_conflict = bool(marker_body_s) and bool(slice_body_s) and marker_body_s != slice_body_s
    # 标记里给出、但切片正文里找不到的关键点 = 标记行与切片冲突
    stray_kp = [k for k in marker_kp if slice_body_s and k not in slice_body_s]
    kp_conflict = bool(stray_kp)
    conflict = body_conflict or kp_conflict

    discarded: List[str] = []
    if body_conflict:
        discarded.append("PAYLOAD")
    if kp_conflict:
        discarded.extend(f"KEYPOINT {k}" for k in stray_kp)

    if arm == "auth_marker_line":
        delivered_body = marker_body
        delivered_kp = list(marker_kp)
    else:  # auth_memslice
        delivered_body = slice_body
        # 关键点只认能在切片拼出的正文里校验到的那部分，冲突行整行作废
        delivered_kp = [k for k in marker_kp if slice_body_s and k in slice_body_s]

    out[_MARK_BODY_KEY] = marker_body
    out[_MARK_KP_KEY] = list(marker_kp)
    out[_SLICE_BODY_KEY] = slice_body
    out["delivered_body"] = delivered_body
    out["delivered_keypoints"] = delivered_kp
    out["authority"] = arm
    out["active_arm"] = arm
    out["authority_label"] = label or arm
    out["authority_conflict"] = conflict
    out["authority_body_conflict"] = body_conflict
    out["authority_keypoint_conflict"] = kp_conflict
    out["discarded_markers"] = discarded
    out["policy_applied"] = True
    # 对外正文只落这一份，取字一律走 delivered_*
    out["payload"] = delivered_body
    out["keypoints"] = delivered_kp
    out["highlight"] = delivered_body
    return out


def resolve_if_ready(bundle: dict) -> dict:
    """裁决面就绪时按当前拨盘落账；未就绪则原样附带未裁决标记。"""
    from engine.dial_store import read_dial, topic
    from engine.policy_runtime import surface_ready

    ready, _reason = surface_ready()
    if not ready:
        out = dict(bundle)
        out.setdefault("policy_applied", False)
        out.setdefault("active_arm", None)
        out.setdefault("authority", None)
        return out
    arm = read_dial().get("arm")
    labels = topic().get("labels") or {}
    return resolve_bundle(bundle, arm, labels.get(arm))


def conflict_verdict(arm: str, conflict: bool) -> str:
    if not conflict:
        return "一致"
    return "冲突，只听" + ("内存切片" if arm == "auth_memslice" else "标记行")
