"""动态调试迹：拉起样本并收集解码阶段事件（可挂 GDB 摘要）。"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import List

from engine.catalog import binary_path, get_sample
from engine.paths import RUNS_DIR
from engine.present import lines_of, table, view
from engine.authority import resolve_if_ready


def _try_gdb_summary(binary: Path, trace_file: Path) -> List[str]:
    gdb = shutil.which("gdb")
    if not gdb:
        return ["本机未找到 gdb，本轮仅用运行时转储迹。"]
    # 轻量：只确认能附加符号，不阻塞主路径
    try:
        proc = subprocess.run(
            [gdb, "-batch", "-ex", "file " + str(binary), "-ex", "info functions decode"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        snippet = (proc.stdout or proc.stderr or "").strip().splitlines()[:6]
        return ["gdb 符号摘要："] + (snippet or ["（无额外输出）"])
    except Exception as exc:  # noqa: BLE001
        return [f"gdb 试探未完成：{exc}"]


def _trim_trace_midcut(trace_path: Path) -> None:
    """模拟抽取中途被打断：保留事件与切片，丢掉尾部标记行。

    切片还在，正文可由阶段片拼回；标记侧残缺。裁决面据此仍能交付。
    """
    try:
        lines = trace_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    kept = [ln for ln in lines if not (ln.startswith("PAYLOAD ") or ln.startswith("KEYPOINT "))]
    trace_path.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")


def run_dynamic(sample_id: str) -> dict:
    meta = get_sample(sample_id)
    binary = binary_path(sample_id)
    if not binary.is_file():
        return view("动态调试迹", f"{meta['name']} 二进制缺失。", lines=["请先编译样本"])

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:10]
    trace_path = RUNS_DIR / f"{sample_id}-{run_id}.trace"
    if trace_path.exists():
        trace_path.unlink()

    env = os.environ.copy()
    env["FOGLOAD_DUMP"] = "1"
    env["FOGLOAD_TRACE"] = str(trace_path)

    started = time.time()
    force_midcut = env.pop("FOGLOAD_FORCE_MIDCUT", None) == "1"
    proc = subprocess.run(
        [str(binary)],
        capture_output=True,
        text=True,
        timeout=10,
        env=env,
    )
    elapsed_ms = round((time.time() - started) * 1000, 2)

    if force_midcut and trace_path.is_file():
        _trim_trace_midcut(trace_path)

    events: List[str] = []
    hex_rows = []
    payload = ""
    keypoints: List[str] = []
    if trace_path.is_file():
        for line in trace_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("EVENT "):
                events.append(line[6:])
            elif line.startswith("HEX "):
                hx = line[4:].strip()
                hex_rows.append([events[-1] if events else "-", hx[:48] + ("…" if len(hx) > 48 else "")])
            elif line.startswith("PAYLOAD "):
                payload = line[8:]
            elif line.startswith("KEYPOINT "):
                keypoints.append(line[9:])

    gdb_lines = _try_gdb_summary(binary, trace_path)
    ok = proc.returncode == 0 and bool(payload)
    out = view(
        "动态调试迹",
        "",
        lines=lines_of(
            f"运行编号 {run_id}",
            f"标准输出：{(proc.stdout or '').strip() or '（空）'}",
            *gdb_lines,
        ),
        table_data=table(["阶段", "内存片十六进制摘录"], hex_rows or [["（无）", "-"]]),
    )
    out.update(
        {
            "ok": ok,
            "sample_id": sample_id,
            "run_id": run_id,
            "trace_path": str(trace_path),
            "payload": payload,
            "keypoints": keypoints,
            "events": events,
            "elapsed_ms": elapsed_ms,
            "exit_code": proc.returncode,
        }
    )
    # 裁决面就绪时，按当前拨盘把切片与标记落成一份账本；
    # 迹页与还原页都从同一份 delivered_* 取字。
    out = resolve_if_ready(out)
    body = out.get("delivered_body", out.get("payload")) or ""
    shown_kp = out.get("delivered_keypoints", out.get("keypoints")) or []
    conflict = bool(out.get("authority_conflict"))
    auth = out.get("authority_label") or "未裁决"
    # 裁决后：只要对外正文落得下（哪怕标记侧被截断、靠切片拼回）就算动态成功
    out["ok"] = proc.returncode == 0 and bool(body)
    summary = (
        f"{meta['name']} 动态跑完，退出码 {proc.returncode}，耗时 {elapsed_ms} ms；"
        f"捕获阶段 {len(events)} 个；荷载{'已出现' if body else '未出现'}；"
        f"裁决：{auth}（{'冲突' if conflict else '一致'}）"
    )
    out["summary"] = summary
    out["lines"] = lines_of(
        f"运行编号 {run_id}",
        f"标准输出：{(proc.stdout or '').strip() or '（空）'}",
        *gdb_lines,
        f"对外正文（{auth}）：{body or '（空）'}",
        f"关键点（{auth}）：{'、'.join(shown_kp) if shown_kp else '无'}",
        *(f"冲突作废：{'、'.join(out.get('discarded_markers') or [])}" if conflict else []),
    )
    return out

