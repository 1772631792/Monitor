"""CSV 导入导出：帧、人工标记和备注。"""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from .model import Frame, ROLE_LABELS, STATUS_LABELS, fmt_ms

MAX_CSV_FRAMES = 30000


def export_csv(path: str | Path, frames: list[Frame]) -> None:
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "序号", "时间", "间隔ms", "周期ms", "方向", "地址", "功能",
            "长度", "摘要", "配对", "状态", "HEX", "人工标记", "标记备注",
            "时间戳", "方向代码", "角色代码", "状态代码", "字段JSON", "协议", "分组代码", "分组",
        ])
        for frame in frames:
            writer.writerow([
                frame.index,
                frame.time_text,
                fmt_ms(frame.dt_ms),
                fmt_ms(frame.period_ms),
                frame.role_text,
                f"0x{frame.addr:02X}" if frame.addr is not None else "",
                f"0x{frame.func:02X}" if frame.func is not None else "",
                len(frame.raw),
                frame.summary,
                frame.pair_text,
                frame.status_text,
                frame.raw.hex(" ").upper(),
                "是" if frame.marked else "",
                frame.mark_note,
                f"{frame.ts:.6f}",
                frame.direction,
                frame.role,
                frame.status,
                json.dumps(frame.fields, ensure_ascii=False),
                frame.protocol,
                frame.group_key,
                frame.group_label,
            ])


def load_csv(path: str | Path) -> list[Frame]:
    """Read exported frames for offline review, including legacy CSV exports."""
    frames: list[Frame] = []
    reverse_status = {label: code for code, label in STATUS_LABELS.items()}
    reverse_role = {label: code for code, label in ROLE_LABELS.items()}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"序号", "时间", "HEX"}.issubset(reader.fieldnames):
            raise ValueError("不是 NekoScope 导出的帧 CSV（缺少序号、时间或 HEX 列）")
        for line, row in enumerate(reader, 2):
            if not any(row.values()):
                continue
            try:
                index = int(row["序号"])
                raw = bytes.fromhex(row["HEX"] or "")
                if not raw:
                    raise ValueError("空 HEX")
                stamp = (row.get("时间戳") or "").strip()
                if stamp:
                    ts = float(stamp)
                else:
                    clock = (row.get("时间") or "00:00:00").split(".")
                    ts = time.mktime(time.strptime(time.strftime("%Y-%m-%d ") + clock[0], "%Y-%m-%d %H:%M:%S"))
                    ts += float("0." + clock[1]) if len(clock) > 1 else 0.0
                status = row.get("状态代码") or reverse_status.get(row.get("状态", ""), "OK")
                direction = row.get("方向代码") or ("TX" if row.get("方向") == "发送" else "RX")
                role = row.get("角色代码") or reverse_role.get(row.get("方向", ""), "?")
                fields_raw = row.get("字段JSON") or "[]"
                parsed_fields = json.loads(fields_raw)
                fields = [(str(name), str(value)) for name, value in parsed_fields]
                frame = Frame(
                    index=index, ts=ts, raw=raw, direction=direction, role=role,
                    addr=_parse_hex_cell(row.get("地址")),
                    func=_parse_hex_cell(row.get("功能")),
                    status=status, summary=row.get("摘要", ""),
                    pair_text=row.get("配对", "") if row.get("配对") != "—" else "",
                    dt_ms=_parse_ms_cell(row.get("间隔ms")),
                    period_ms=_parse_ms_cell(row.get("周期ms")),
                    fields=fields, protocol=row.get("协议", ""),
                    group_key=row.get("分组代码", "") or "",
                    group_label=row.get("分组", "") or "",
                    marked=(row.get("人工标记", "") or "").strip() in ("是", "1", "true", "True"),
                    mark_note=row.get("标记备注", "") or "",
                    time_cache=row.get("时间", "") or "",
                )
                frame.build_search_cache()
                frame.rebuild_dynamic()
                frames.append(frame)
            except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
                raise ValueError(f"第 {line} 行无法导入：{exc}") from exc
            if len(frames) > MAX_CSV_FRAMES:
                raise ValueError(
                    f"CSV 超过 {MAX_CSV_FRAMES} 帧，请先拆分或只保留需要分析的片段"
                )
    return frames


def _parse_hex_cell(value: str | None) -> int | None:
    value = (value or "").strip()
    return int(value, 16) if value.startswith("0x") else None


def _parse_ms_cell(value: str | None) -> float | None:
    value = (value or "").strip()
    if not value or value == "—":
        return None
    return float(value[:-1]) * 1000 if value.endswith("s") else float(value)
