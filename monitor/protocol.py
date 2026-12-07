"""分帧与协议解析：Modbus RTU / ASCII / TCP、宇电 AIBus、文本行、原始字节。

设计原则：分帧失败也要把字节显示出来，并把错误标出来——找问题时，
"没解析出来"本身也是信息。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .model import (
    AIBUS_CMD_NAMES,
    AIBUS_PARAM_NAMES,
    AIBUS_STATUS_BITS,
    EXC_NAMES,
    FUNC_NAMES,
    FUNC_SHORT,
)


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc


def append_crc(data: bytes) -> bytes:
    return data + struct.pack("<H", crc16_modbus(data))


def crc_ok(frame: bytes) -> bool:
    if len(frame) < 4:
        return False
    expected = struct.unpack("<H", frame[-2:])[0]
    return crc16_modbus(frame[:-2]) == expected


def aibus_checksum(addr: int, cmd: int, param: int, value: int = 0) -> int:
    """宇电 AIBus 16 位校验：参数代号×256 + 命令 + 地址 + 写入值。"""

    return (param * 256 + cmd + addr + value) & 0xFFFF


def _aibus_response_addr(data: bytes, hints: set[int] | None = None) -> int | None:
    """响应不含地址，用校验反推：addr = 校验 - PV - SV - (状态字A:MV) - 参数值。

    若已知总线上的仪表地址（来自请求帧），优先用已知地址验算；这样校验错的
    帧不会被“反推”成一个随机但看似合法的地址。
    """

    if len(data) < 10:
        return None
    pv = int.from_bytes(data[0:2], "little")
    sv = int.from_bytes(data[2:4], "little")
    status_mv = (data[5] << 8) | data[4]
    param = int.from_bytes(data[6:8], "little")
    check = int.from_bytes(data[8:10], "little")
    base = pv + sv + status_mv + param
    if hints:
        for addr in hints:
            if (base + addr) & 0xFFFF == check:
                return addr
        return None
    addr = (check - base) & 0xFFFF
    return addr if addr <= 0xFF else None


def lrc8(data: bytes) -> int:
    return (-sum(data)) & 0xFF


COMPOWAY_END_CODES = {
    "00": "正常结束",
    "0F": "命令错误",
    "10": "奇偶校验错",
    "11": "帧错误",
    "12": "溢出错误",
    "13": "BCC 错误",
    "14": "格式错误",
    "16": "子地址错误",
    "18": "帧长度错误",
}

# 常见 4 字符 MRC/SRC；用于区分“子地址 + SID + 命令”的请求与“子地址 + 结束码”的响应
COMPOWAY_COMMANDS = {
    "0101", "0102", "0103", "0104", "0105",
    "0201", "0202", "0301", "0302", "0401", "0402",
    "0501", "0502", "0601", "0602", "0801",
    "3005", "3006", "3007", "3008",
    "3010", "3011", "3012", "3013", "3014", "3015", "3016",
}

FINS_TCP_COMMANDS = {
    0: "节点地址请求",
    1: "节点地址响应",
    2: "FINS 帧",
    3: "发送错误通知",
}

FINS_COMMAND_NAMES = {
    0x0101: "存储区读",
    0x0102: "存储区写",
    0x0103: "存储区填充",
    0x0104: "多存储区读",
    0x0105: "存储区转送",
    0x0201: "参数区读",
    0x0202: "参数区写",
    0x0203: "参数区填充",
    0x0401: "切换到 RUN",
    0x0402: "切换到 PROGRAM",
    0x0501: "控制器数据读",
    0x0502: "控制器数据写",
    0x0601: "控制器状态读",
    0x0602: "控制器状态写",
    0x0701: "时钟读",
    0x0702: "时钟写",
    0x2101: "错误清除",
    0x2201: "错误日志读",
    0x2202: "错误日志清除",
    0x2301: "文件读",
    0x2302: "文件写",
    0x2303: "文件删除",
    0x2304: "文件复制",
    0x2305: "文件改名",
    0x2306: "文件创建 / 删除",
    0x2307: "文件列表",
    0x2308: "文件传输",
}

FINS_AREA_NAMES = {
    0x00: "CIO",
    0x01: "WR",
    0x02: "HR",
    0x03: "AR",
    0x09: "TIM",
    0x0A: "CNT",
    0x82: "DM",
    0xA0: "EM0",
    0xA1: "EM1",
    0xA2: "EM2",
    0xA3: "EM3",
    0xB0: "CIO 位",
    0xB1: "WR 位",
    0xB2: "HR 位",
    0xB3: "AR 位",
}

CAN_DLC_LENGTHS = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8,
                   9: 12, 10: 16, 11: 20, 12: 24, 13: 32, 14: 48, 15: 64}


def compoway_bcc(data: bytes) -> int:
    """CompoWay/F 的 BCC：节点号到 ETX（含）逐字节异或。"""

    value = 0
    for byte in data:
        value ^= byte
    return value


def _be32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 4], "big")


def _fins_command_name(func: int | None) -> str:
    if func is None:
        return "命令 —"
    return FINS_COMMAND_NAMES.get(func, f"命令 {func:04X}")


def _fins_area_name(code: int) -> str:
    return FINS_AREA_NAMES.get(code, f"区域 {code:02X}")


def _be16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset:offset + 2], "big")


def _preview(payload: bytes, limit: int = 8) -> str:
    if not payload:
        return ""
    text = " ".join(f"{b:02X}" for b in payload[:limit])
    return text + (" …" if len(payload) > limit else "")


def _text_preview(payload: bytes, limit: int = 48) -> str:
    text = payload.decode("utf-8", errors="replace")
    text = "".join(ch if ch.isprintable() else "·" for ch in text)
    return text[:limit] + ("…" if len(text) > limit else "")


@dataclass
class Decoded:
    addr: int | None = None
    func: int | None = None
    param: int | None = None
    role: str = "?"
    status: str = "OK"
    summary: str = ""
    fields: list[tuple[str, str]] = field(default_factory=list)
    ambiguous: bool = False
    note: str = ""


def decode_frame(raw: bytes, kind: str, aibus_addrs: set[int] | None = None) -> Decoded:
    """按分帧类型解析一帧；任何异常都退化为原始字节，不抛到界面。

    ``aibus_addrs`` 是已知的 AIBus 仪表地址，用于校验不带地址的响应帧。
    """

    try:
        if kind in ("rtu", "ascii", "tcp"):
            return _decode_modbus(raw, kind)
        if kind == "aibus":
            return _decode_aibus(raw, aibus_addrs)
        if kind == "compoway":
            return _decode_compoway(raw)
        if kind == "fins":
            return _decode_fins(raw)
        if kind == "can":
            return _decode_can(raw)
        if kind == "text":
            return _decode_text(raw)
    except Exception as exc:  # 畸形帧不能把界面带崩
        decoded = Decoded()
        decoded.status = "NOISE"
        decoded.summary = f"解析失败 · {len(raw)} 字节"
        decoded.note = f"{type(exc).__name__}: {exc}"
        decoded.fields = [("错误", decoded.note), ("长度", f"{len(raw)} 字节")]
        return decoded
    return _decode_raw(raw)


def _decode_raw(raw: bytes) -> Decoded:
    decoded = Decoded()
    if not raw:
        decoded.status = "TRUNC"
        decoded.summary = "空帧"
        return decoded
    if len(raw) > 256:
        decoded.status = "NOISE"
        decoded.summary = f"原始 {len(raw)} 字节"
    else:
        decoded.summary = f"{len(raw)} 字节 · {_text_preview(raw, 36)}"
    decoded.fields = [
        ("长度", f"{len(raw)} 字节"),
        ("HEX", raw.hex(" ").upper()),
    ]
    return decoded


def _decode_text(raw: bytes) -> Decoded:
    decoded = Decoded()
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
    shown = "".join(ch if ch.isprintable() else "·" for ch in text).strip()
    decoded.summary = shown[:120] if shown else f"{len(raw)} 字节"
    decoded.fields = [("文本", shown), ("长度", f"{len(raw)} 字节")]
    return decoded


def _decode_can(raw: bytes) -> Decoded:
    """CAN / SLCAN：t/T 标准/扩展数据帧，r/R 远程帧，d/D CAN FD。

    适配器信息行（V、N、F 等）也保留在报文流里，方便确认设备状态。
    """

    decoded = Decoded()
    text = raw.decode("ascii", errors="replace").strip("\r\n ")
    if not text:
        decoded.status = "TRUNC"
        decoded.summary = "空 CAN 帧"
        return decoded

    prefix = text[0]
    if prefix not in "tTrRdD":
        decoded.role = "?"
        decoded.summary = f"CAN 适配器信息 · {text[:36]}"
        decoded.fields = [("内容", text[:120]), ("长度", f"{len(raw)} 字节")]
        return decoded

    extended = prefix in "TRD"
    remote = prefix in "rR"
    fd = prefix in "dD"
    id_len = 8 if extended else 3
    if len(text) < id_len + 2:
        decoded.status = "TRUNC"
        decoded.summary = "CAN 帧过短"
        decoded.fields = [("内容", text), ("长度", f"{len(raw)} 字节")]
        return decoded

    id_text = text[1:1 + id_len]
    dlc_text = text[1 + id_len:2 + id_len]
    try:
        can_id = int(id_text, 16)
        dlc = int(dlc_text, 16)
    except ValueError:
        decoded.status = "NOISE"
        decoded.summary = "CAN ID / DLC 不是十六进制"
        decoded.fields = [("内容", text), ("长度", f"{len(raw)} 字节")]
        return decoded
    if not fd and dlc > 8:
        decoded.status = "NOISE"
        decoded.summary = f"CAN DLC {dlc} 超过 8（非 CAN FD 帧）"
        decoded.fields = [("内容", text), ("长度", f"{len(raw)} 字节")]
        return decoded

    decoded.addr = can_id
    decoded.param = dlc
    decoded.role = "?"

    length = CAN_DLC_LENGTHS.get(dlc, dlc) if fd else dlc
    if remote:
        length = 0
    data_text = text[2 + id_len:]
    required = length * 2
    if len(data_text) < required:
        decoded.status = "TRUNC"
        decoded.summary = f"CAN 0x{can_id:X} DLC {dlc} 数据不足"
        decoded.fields = [
            ("ID", f"0x{can_id:X}"),
            ("DLC", str(dlc)),
            ("内容", text),
            ("长度", f"{len(raw)} 字节"),
        ]
        return decoded

    try:
        data = bytes.fromhex(data_text[:required]) if required else b""
    except ValueError:
        decoded.status = "NOISE"
        decoded.summary = "CAN 数据不是十六进制"
        decoded.fields = [("内容", text), ("长度", f"{len(raw)} 字节")]
        return decoded

    if len(data_text) > required:
        decoded.status = "CHECK"
        decoded.note = "DLC 之后还有多余字符"

    id_display = f"0x{can_id:08X}" if extended else f"0x{can_id:03X}"
    kind = "扩展帧" if extended else "标准帧"
    if fd:
        kind += " · CAN FD"
    if remote:
        kind += " · 远程帧"
    summary = f"{id_display} [{'R' if remote else ''}{dlc}]"
    if data:
        summary += " " + data.hex(" ").upper()[:36]
    decoded.summary = summary

    decoded.fields = [
        ("帧类型", kind),
        ("ID", f"{id_display}（{can_id}）"),
        ("DLC", f"{dlc}" + (f"（{length} 字节）" if fd else "")),
    ]
    if data:
        decoded.fields.append(("数据", data.hex(" ").upper()))
        decoded.fields.append(("ASCII", "".join(chr(b) if 32 <= b < 127 else "·" for b in data)))
    decoded.fields.append(("长度", f"{len(raw)} 字节"))
    return decoded


def _decode_compoway(raw: bytes) -> Decoded:
    """CompoWay/F：STX + 节点 + 内容 + ETX + BCC + CR。

    不同设备的命令文本长度不一致（4 字符 MRC/SRC 或 2 字符命令），
    这里只做框架级校验和内容展示，方向由用户在报文内容里判断。
    """

    decoded = Decoded()
    if len(raw) < 6 or raw[0] != 0x02:
        decoded.status = "NOISE"
        decoded.summary = f"CompoWay/F 帧头缺失 · {len(raw)} 字节"
        decoded.fields = [("长度", f"{len(raw)} 字节"), ("HEX", raw.hex(" ").upper())]
        return decoded
    if raw[-1] != 0x0D or raw[-4] != 0x03:
        decoded.status = "TRUNC"
        decoded.summary = "CompoWay/F 帧尾不完整"
        decoded.fields = [("长度", f"{len(raw)} 字节"), ("HEX", raw.hex(" ").upper())]
        return decoded

    body = raw[1:-3]
    text_body = raw[1:-4]
    bcc_raw = raw[-3:-1]
    bcc_calc = compoway_bcc(body)
    try:
        bcc_rx = int(bcc_raw.decode("ascii"), 16)
    except (UnicodeDecodeError, ValueError):
        bcc_rx = None

    text = text_body.decode("ascii", errors="replace")
    node = text[:2]
    rest = text[2:]
    decoded.addr = int(node) if node.isdigit() else None

    if bcc_rx is None:
        decoded.status = "CHECK"
        decoded.note = "BCC 不是两位十六进制"
        bcc_text = bcc_raw.decode("ascii", errors="replace")
    elif bcc_rx != bcc_calc:
        decoded.status = "CHECK"
        decoded.note = f"BCC 错：{bcc_rx:02X}，应为 {bcc_calc:02X}"
        bcc_text = f"{bcc_rx:02X} ✗ 应为 {bcc_calc:02X}"
    else:
        bcc_text = f"{bcc_rx:02X} ✓"

    role = "?"
    summary = ""
    fields: list[tuple[str, str]] = [("节点号", node or "—")]

    if len(rest) >= 7 and rest[0:2] == "00" and rest[3:7].upper() in COMPOWAY_COMMANDS:
        # 请求：子地址(2) + SID(1) + MRC/SRC(4) + 数据
        sub, sid, command = rest[0:2], rest[2], rest[3:7].upper()
        data = rest[7:]
        role = "REQ"
        decoded.func = int(command, 16)
        summary = f"节点 {node} · {command}"
        if data:
            summary += f" · {data[:24]}"
        fields.extend([("子地址", sub), ("SID", sid), ("命令", command)])
        if data:
            fields.append(("数据", data[:120]))
    elif len(rest) >= 4 and rest[0:2] == "00" and rest[2:4].upper() in COMPOWAY_END_CODES:
        # 响应：子地址(2) + 结束码(2) + 数据
        sub, end = rest[0:2], rest[2:4].upper()
        data = rest[4:]
        end_name = COMPOWAY_END_CODES[end]
        role = "RSP"
        summary = f"节点 {node} · 结束码 {end} {end_name}"
        if data:
            summary += f" · {data[:24]}"
        fields.extend([("子地址", sub), ("结束码", f"{end} {end_name}")])
        if data:
            fields.append(("数据", data[:120]))
        if end != "00" and decoded.status == "OK":
            decoded.status = "EXC"
            decoded.note = f"结束码 {end}：{end_name}"
    else:
        # 2 字符命令方言或未知布局：按原文展示，不强行判断方向
        summary = f"节点 {node} · {rest[:28] or '空'}"
        fields.append(("内容", rest[:120] or "—"))
        command = rest[:2]
        if command and all(ch in "0123456789ABCDEFabcdef" for ch in command):
            decoded.func = int(command, 16)

    decoded.role = role
    if bcc_rx is not None and bcc_rx != bcc_calc:
        summary += " · BCC 错"
    decoded.summary = summary
    fields.append(("BCC", bcc_text))
    fields.append(("长度", f"{len(raw)} 字节"))
    decoded.fields = fields
    return decoded


def _decode_fins(raw: bytes) -> Decoded:
    """FINS/TCP：4 字节 FINS 头 + 长度 + 命令 + 错误码 + FINS 帧。"""

    decoded = Decoded()
    if not raw.startswith(b"FINS"):
        if len(raw) < 10:
            decoded.status = "NOISE"
            decoded.summary = f"FINS 帧头缺失 · {len(raw)} 字节"
            decoded.fields = [("长度", f"{len(raw)} 字节"), ("HEX", raw.hex(" ").upper())]
            return decoded
        return _decode_fins_frame(raw, decoded)
    if len(raw) < 16:
        decoded.status = "TRUNC"
        decoded.summary = "FINS/TCP 头部不完整"
        decoded.fields = [("长度", f"{len(raw)} 字节"), ("HEX", raw.hex(" ").upper())]
        return decoded

    length = _be32(raw, 4)
    command = _be32(raw, 8)
    error = _be32(raw, 12)
    payload = raw[16:8 + length] if length >= 8 else b""
    decoded.fields = [
        ("头部", "FINS/TCP"),
        ("长度", f"{length} 字节"),
        ("头部命令", f"0x{command:08X} {FINS_TCP_COMMANDS.get(command, '未知')}"),
        ("头部错误", f"0x{error:08X}"),
    ]
    if error:
        decoded.status = "EXC"
        decoded.summary = f"FINS/TCP 错误 0x{error:08X}"
        decoded.note = "FINS/TCP 头部返回错误码"
        return decoded
    if command in (0, 1):
        node = int.from_bytes(payload[-4:], "big") if len(payload) >= 4 else None
        decoded.addr = node
        decoded.role = "?"
        name = FINS_TCP_COMMANDS.get(command, "节点地址")
        suffix = f" · 节点 0x{node:04X}" if node is not None else ""
        decoded.summary = f"FINS/TCP {name}{suffix}"
        if node is not None:
            decoded.fields.append(("节点地址", f"0x{node:04X}（{node}）"))
        decoded.fields.append(("长度", f"{len(raw)} 字节"))
        return decoded
    if command == 3:
        decoded.status = "EXC"
        decoded.summary = "FINS/TCP 发送错误通知"
        decoded.note = "对端报告 FINS 帧发送失败"
        return decoded
    if not payload:
        decoded.status = "TRUNC"
        decoded.summary = "FINS/TCP 头后没有 FINS 帧"
        return decoded
    return _decode_fins_frame(payload, decoded)


def _decode_fins_frame(raw: bytes, decoded: Decoded | None = None) -> Decoded:
    decoded = decoded or Decoded()
    if len(raw) < 10:
        decoded.status = "TRUNC"
        decoded.summary = "FINS 帧过短"
        decoded.fields.append(("长度", f"{len(raw)} 字节"))
        return decoded

    icf = raw[0]
    # ICF bit6：0 命令、1 响应（常见请求 0x80、响应 0xC0）
    response = bool(icf & 0x40)
    dna, da1, da2 = raw[3], raw[4], raw[5]
    sna, sa1, sa2 = raw[6], raw[7], raw[8]
    sid = raw[9]
    addr = sa1 if response else da1
    decoded.role = "RSP" if response else "REQ"
    decoded.addr = addr

    if len(raw) < 12:
        decoded.status = "TRUNC"
        decoded.summary = "FINS 命令码缺失"
        return decoded

    mrc, src = raw[10], raw[11]
    func = (mrc << 8) | src
    decoded.func = func
    decoded.fields.extend([
        ("目标", f"{dna:02X}-{da1:02X}-{da2:02X}"),
        ("源", f"{sna:02X}-{sa1:02X}-{sa2:02X}"),
        ("SID", f"{sid:02X}"),
        ("命令", f"{mrc:02X}{src:02X} {_fins_command_name(func)}"),
    ])

    if response:
        if len(raw) < 14:
            decoded.status = "TRUNC"
            decoded.summary = "FINS 响应码缺失"
            return decoded
        mres, sres = raw[12], raw[13]
        data = raw[14:]
        normal = mres == 0 and sres == 0
        decoded.status = "OK" if normal else "EXC"
        decoded.summary = (
            f"FINS {addr:02X} · {_fins_command_name(func)} 响应 · "
            + ("正常" if normal else f"错误 {mres:02X} {sres:02X}")
        )
        decoded.fields.append(
            ("响应码", f"{mres:02X} {sres:02X}" + ("" if normal else "（错误）"))
        )
        if data:
            decoded.fields.append(("数据", _preview(data, 16)))
        return decoded

    data = raw[12:]
    summary = f"FINS {addr:02X} · {_fins_command_name(func)}"
    if func in (0x0101, 0x0102, 0x0103, 0x0104, 0x0105) and len(data) >= 6:
        area = data[0]
        address = int.from_bytes(data[1:4], "big")
        count = int.from_bytes(data[4:6], "big")
        summary += f" · {_fins_area_name(area)} {address:06X} ×{count}"
        decoded.fields.extend([
            ("区域", _fins_area_name(area)),
            ("地址", f"{address:06X}"),
            ("数量", str(count)),
        ])
        if len(data) > 6:
            decoded.fields.append(("写入数据", _preview(data[6:], 16)))
    elif data:
        decoded.fields.append(("数据", _preview(data, 16)))
    decoded.summary = summary
    return decoded


def _decode_modbus(raw: bytes, kind: str) -> Decoded:
    decoded = Decoded()
    if kind == "tcp":
        if len(raw) < 8:
            decoded.status = "TRUNC"
            decoded.summary = "MBAP 帧过短"
            decoded.fields = [("长度", f"{len(raw)} 字节")]
            return decoded
        unit = raw[6]
        data = bytes([unit]) + raw[7:]
        decoded.fields.extend([
            ("事务号", f"0x{_be16(raw, 0):04X}"),
            ("协议号", f"0x{_be16(raw, 2):04X}"),
            ("MBAP 长度", f"{_be16(raw, 4)}"),
        ])
        decoded.addr = unit
        decoded.func = data[1]
        decoded.fields.append(("长度", f"{len(raw)} 字节"))
        decoded.fields.append(("校验", "MBAP 长度字段"))
        return _parse_pdu(data, decoded, oks=True)

    if kind == "ascii":
        text = raw.strip(b"\r\n")
        if not text.startswith(b":"):
            decoded.status = "TRUNC"
            decoded.summary = "ASCII 帧缺少冒号"
            return decoded
        try:
            body = bytes.fromhex(text[1:].decode("ascii"))
        except ValueError:
            decoded.status = "NOISE"
            decoded.summary = "ASCII 十六进制非法"
            decoded.fields = [("长度", f"{len(raw)} 字节")]
            return decoded
        if len(body) < 3:
            decoded.status = "TRUNC"
            decoded.summary = "ASCII 帧过短"
            return decoded

        calc = lrc8(body[:-1])
        ok = calc == body[-1]
        data = body[:-1]
        decoded.fields.append(("LRC", f"{body[-1]:02X} {'✓' if ok else f'✗ 应为 {calc:02X}'}"))
        decoded.addr = data[0]
        decoded.func = data[1]
        decoded.fields.append(("长度", f"{len(raw)} 字节（ASCII）"))
        return _parse_pdu(data, decoded, oks=ok)

    # Modbus RTU
    if len(raw) < 4:
        decoded.status = "TRUNC"
        decoded.summary = "帧过短"
        decoded.fields = [("长度", f"{len(raw)} 字节")]
        return decoded
    ok = crc_ok(raw)
    expected = struct.unpack("<H", raw[-2:])[0]
    actual = crc16_modbus(raw[:-2])
    data = raw[:-2]
    decoded.addr = data[0]
    decoded.func = data[1]
    decoded.fields.append(("长度", f"{len(raw)} 字节"))
    decoded.fields.append(
        ("CRC", f"{expected:04X} {'✓' if ok else f'✗ 应为 {actual:04X}'}")
    )
    if not ok:
        decoded.status = "CRC"
        decoded.note = "CRC 校验失败"
    return _parse_pdu(data, decoded, oks=ok)


def _aibus_signed16(word: int) -> int:
    return word - 0x10000 if word >= 0x8000 else word


def _aibus_alarm_text(status: int) -> str:
    names = [name for bit, name in AIBUS_STATUS_BITS.items() if status & (1 << bit)]
    return "、".join(names) if names else "无报警"


def _decode_aibus(raw: bytes, aibus_addrs: set[int] | None = None) -> Decoded:
    decoded = Decoded()
    if len(raw) == 8:
        return _decode_aibus_request(raw, decoded)
    if len(raw) == 10:
        return _decode_aibus_response(raw, decoded, aibus_addrs)
    decoded.status = "TRUNC" if len(raw) < 8 else "NOISE"
    decoded.summary = f"AIBus 帧长异常 · {len(raw)} 字节"
    decoded.fields = [
        ("长度", f"{len(raw)} 字节"),
        ("HEX", raw.hex(" ").upper()),
    ]
    return decoded


def _decode_aibus_request(raw: bytes, decoded: Decoded) -> Decoded:
    addr = raw[0] & 0x7F
    cmd = raw[2]
    param = raw[3]
    value_word = int.from_bytes(raw[4:6], "little")
    check = int.from_bytes(raw[6:8], "little")
    expected = aibus_checksum(addr, cmd, param, value_word if cmd == 0x43 else 0)
    looks_valid = raw[0] == raw[1] and cmd in AIBUS_CMD_NAMES
    ok = looks_valid and check == expected

    if not looks_valid:
        decoded.status = "NOISE"
        decoded.summary = f"非 AIBus 请求 · {raw.hex(' ').upper()[:23]}"
        decoded.fields = [
            ("长度", "8 字节"),
            ("HEX", raw.hex(" ").upper()),
        ]
        return decoded

    name = AIBUS_PARAM_NAMES.get(param, f"参数 0x{param:02X}")
    decoded.role = "REQ"
    decoded.addr = addr
    decoded.func = cmd
    decoded.param = param
    if cmd == 0x43:
        decoded.summary = f"写 {name} = {_aibus_signed16(value_word)}"
    else:
        decoded.summary = f"读 {name}"
    decoded.fields = [
        ("仪表地址", f"0x{addr:02X} ({addr})"),
        ("命令", f"0x{cmd:02X} {AIBUS_CMD_NAMES[cmd]}"),
        ("参数代号", f"0x{param:02X} {name}"),
    ]
    if cmd == 0x43:
        decoded.fields.append(("写入值", f"{_aibus_signed16(value_word)} (0x{value_word:04X})"))
    decoded.fields.append(("校验", f"{check:04X} {'✓' if ok else f'✗ 应为 {expected:04X}'}"))
    decoded.fields.append(("长度", "8 字节"))
    if not ok:
        decoded.status = "CHECK"
        decoded.note = "校验失败"
    return decoded


def _decode_aibus_response(
    raw: bytes,
    decoded: Decoded,
    aibus_addrs: set[int] | None = None,
) -> Decoded:
    pv_word = int.from_bytes(raw[0:2], "little")
    sv_word = int.from_bytes(raw[2:4], "little")
    mv_raw = raw[4]
    status_word = raw[5]
    param_word = int.from_bytes(raw[6:8], "little")
    check = int.from_bytes(raw[8:10], "little")
    addr = _aibus_response_addr(raw, aibus_addrs)
    ok = addr is not None
    mv = mv_raw - 256 if mv_raw >= 128 else mv_raw
    pv = _aibus_signed16(pv_word)
    sv = _aibus_signed16(sv_word)

    decoded.role = "RSP"
    decoded.addr = addr
    decoded.summary = f"PV {pv} · SV {sv} · MV {mv}%"
    decoded.fields = []
    if ok:
        decoded.fields.append(("仪表地址", f"0x{addr:02X} ({addr})"))
    decoded.fields.extend([
        ("PV 测量值", f"{pv} (0x{pv_word:04X})"),
        ("SV 设定值", f"{sv} (0x{sv_word:04X})"),
        ("MV 输出", f"{mv}% (0x{mv_raw:02X})"),
        ("状态字A", f"0x{status_word:02X} · {_aibus_alarm_text(status_word)}"),
        ("参数值", f"{_aibus_signed16(param_word)} (0x{param_word:04X})"),
    ])
    check_state = "✓" if ok else ("✗ 与已知地址不符" if aibus_addrs else "✗ 地址不可反推")
    decoded.fields.append(("校验", f"{check:04X} {check_state}"))
    decoded.fields.append(("长度", "10 字节"))
    decoded.fields.append(("HEX", raw.hex(" ").upper()))
    if ok:
        decoded.note = f"仪表 0x{addr:02X}"
    else:
        decoded.status = "CHECK"
        decoded.note = (
            "校验与已知仪表地址不符"
            if aibus_addrs
            else "校验不匹配，无法反推仪表地址"
        )
    return decoded


def _parse_pdu(data: bytes, decoded: Decoded, oks: bool) -> Decoded:
    """data = 从站地址 + 功能码 + 数据（不含 CRC/LRC）。"""

    addr = data[0]
    func = data[1]
    decoded.addr = addr
    decoded.func = func
    base_func = func & 0x7F
    func_name = FUNC_NAMES.get(base_func, "")
    func_short = FUNC_SHORT.get(base_func, func_name)
    decoded.fields.insert(0, ("从站地址", f"0x{addr:02X} ({addr})"))
    decoded.fields.insert(
        1, ("功能码", f"0x{func:02X} {func_name}" if func_name else f"0x{func:02X}")
    )

    if func & 0x80:
        code = data[2] if len(data) > 2 else 0
        name = EXC_NAMES.get(code, "未知异常")
        decoded.role = "RSP"
        decoded.summary = f"异常 {code:02X} · {name}"
        decoded.fields.append(("异常码", f"0x{code:02X} {name}"))
        if decoded.status == "OK":
            decoded.status = "EXC"
        return decoded

    if len(data) < 4:
        decoded.status = "TRUNC"
        decoded.summary = "PDU 过短"
        return decoded

    rest = data[2:]
    payload = b""
    role = "?"
    summary = ""
    ambiguous = False

    if base_func in (1, 2, 3, 4):
        if len(data) == 6:
            role = "REQ"
            start = _be16(data, 2)
            qty = _be16(data, 4)
            summary = f"{func_short} {start:04X}×{qty}"
            decoded.fields.extend([
                ("起始地址", f"0x{start:04X} ({start})"),
                ("数量", str(qty)),
            ])
        elif len(data) >= 3:
            role = "RSP"
            count = data[2]
            payload = data[3:3 + count]
            if len(payload) < count:
                decoded.status = "TRUNC"
            summary = f"{count} 字节 · {_preview(payload, 8)}"
            decoded.fields.extend([
                ("字节数", str(count)),
                ("数据", _preview(payload, 32) or "—"),
            ])
            if base_func in (3, 4) and len(payload) >= 2:
                values = []
                for offset in range(0, min(len(payload), 8), 2):
                    values.append(str(_be16(payload, offset)))
                if values:
                    decoded.fields.append(("前几个寄存器", ", ".join(values)))
        else:
            decoded.status = "TRUNC"
            summary = "读寄存器帧过短"

    elif base_func in (5, 6):
        if len(data) == 6:
            start = _be16(data, 2)
            value = _be16(data, 4)
            ambiguous = True
            if base_func == 5:
                on = value == 0xFF00
                summary = f"写 {start:04X}={'ON' if on else 'OFF'}"
                decoded.fields.extend([
                    ("线圈地址", f"0x{start:04X}"),
                    ("值", "ON (0xFF00)" if on else f"OFF (0x{value:04X})"),
                ])
            else:
                summary = f"写 {start:04X}={value}"
                decoded.fields.extend([
                    ("寄存器", f"0x{start:04X}"),
                    ("值", f"{value} (0x{value:04X})"),
                ])
        else:
            decoded.status = "TRUNC"
            summary = "写单寄存器帧长度异常"

    elif base_func == 8:
        if len(data) == 6:
            sub = _be16(data, 2)
            ambiguous = True
            summary = f"诊断 子功能 0x{sub:04X}"
            decoded.fields.append(("子功能", f"0x{sub:04X}"))
        else:
            decoded.status = "TRUNC"
            summary = "诊断帧长度异常"

    elif base_func in (15, 16):
        if len(data) == 6:
            role = "RSP"
            start = _be16(data, 2)
            qty = _be16(data, 4)
            summary = f"已写 {qty} 个 @{start:04X}"
            decoded.fields.extend([
                ("起始地址", f"0x{start:04X}"),
                ("数量", str(qty)),
            ])
        elif len(data) >= 7:
            role = "REQ"
            start = _be16(data, 2)
            qty = _be16(data, 4)
            count = data[6]
            payload = data[7:7 + count]
            summary = f"写 {qty} 个 @{start:04X}"
            decoded.fields.extend([
                ("起始地址", f"0x{start:04X}"),
                ("数量", str(qty)),
                ("字节数", str(count)),
                ("数据", _preview(payload, 24) or "—"),
            ])
            if len(payload) < count:
                decoded.status = "TRUNC"
        else:
            decoded.status = "TRUNC"
            summary = "写多个帧过短"

    elif base_func == 23:
        rsp_len = 3 + data[2] if len(data) >= 3 else -1
        req_len = 11 + data[10] if len(data) >= 11 else -1
        as_request = req_len == len(data) and rsp_len != len(data)
        if as_request or (req_len == len(data) and rsp_len != len(data)):
            role = "REQ"
            r_start = _be16(data, 2)
            r_qty = _be16(data, 4)
            w_start = _be16(data, 6)
            w_qty = _be16(data, 8)
            count = data[10]
            payload = data[11:11 + count]
            summary = f"读 {r_qty} @0x{r_start:04X} · 写 {w_qty} @0x{w_start:04X}"
            decoded.fields.extend([
                ("读起始", f"0x{r_start:04X}"),
                ("读数量", str(r_qty)),
                ("写起始", f"0x{w_start:04X}"),
                ("写数量", str(w_qty)),
                ("写入数据", _preview(payload, 24) or "—"),
            ])
        elif rsp_len == len(data) or len(data) >= 3:
            role = "RSP"
            count = data[2]
            payload = data[3:3 + count]
            summary = f"读出 {count} 字节"
            decoded.fields.extend([
                ("字节数", str(count)),
                ("数据", _preview(payload, 24) or "—"),
            ])
        else:
            decoded.status = "TRUNC"
            summary = "读写多寄存器帧过短"

    else:
        payload = data[2:]
        summary = f"功能 0x{func:02X} · {len(data)} 字节"
        decoded.fields.extend([
            ("功能数据", _preview(payload, 32) or "—"),
        ])

    if decoded.status == "OK" and not oks:
        decoded.status = "CRC"

    decoded.role = role
    decoded.ambiguous = ambiguous
    decoded.summary = summary
    return decoded


def rtu_candidates(buf: bytes | bytearray) -> list[int]:
    """按功能码猜 Modbus RTU 帧长：请求定长，响应看字节数。"""

    if len(buf) < 2:
        return []
    func = buf[1]
    if func & 0x80:
        return [5]
    if func in (1, 2, 3, 4, 5, 6, 8):
        lengths = [8]
        if len(buf) >= 3:
            lengths.append(5 + buf[2])
    elif func in (15, 16):
        lengths = [8]
        if len(buf) >= 7:
            lengths.append(9 + buf[6])
    elif func == 23:
        lengths = []
        if len(buf) >= 3:
            lengths.append(5 + buf[2])
        if len(buf) >= 11:
            lengths.append(13 + buf[10])
        if not lengths:
            return []
    else:
        return [8]
    return sorted({length for length in lengths if 4 <= length <= 260})


class BaseFramer:
    kind = "raw"

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        self.buf.extend(data)
        return self._parse(final=False)

    def flush(self) -> list[bytes]:
        frames = self._parse(final=True)
        if self.buf:
            frames.append(bytes(self.buf))
            self.buf.clear()
        return frames

    def buffered(self) -> int:
        return len(self.buf)

    def reset(self) -> None:
        self.buf.clear()

    def _parse(self, final: bool) -> list[bytes]:
        return []


class ModbusRtuFramer(BaseFramer):
    kind = "rtu"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            if len(self.buf) < 4:
                break
            candidates = self._candidates()
            if not candidates:
                if len(self.buf) > 300:
                    out.append(bytes(self.buf[:1]))
                    del self.buf[:1]
                    continue
                break
            full = [length for length in candidates if length <= len(self.buf)]
            if not full:
                break
            valid = [length for length in full if crc_ok(bytes(self.buf[:length]))]
            has_longer = any(length > len(self.buf) for length in candidates)
            if valid:
                length = min(valid)
            elif has_longer and not final:
                break
            elif len(self.buf) > 8:
                # 校验失败但长度字段可信：按较长候选切，保留整帧让用户看到 CRC 错
                length = max(full)
            else:
                length = min(full)
            out.append(bytes(self.buf[:length]))
            del self.buf[:length]
        return out

    def _candidates(self) -> list[int]:
        return rtu_candidates(self.buf)


class ModbusAsciiFramer(BaseFramer):
    kind = "ascii"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            start = self.buf.find(b":")
            if start < 0:
                if len(self.buf) > 1024:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            if start > 0:
                del self.buf[:start]
            end = self.buf.find(b"\r\n")
            if end < 0:
                if len(self.buf) > 1024:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            out.append(bytes(self.buf[:end + 2]))
            del self.buf[:end + 2]
        return out


class ModbusTcpFramer(BaseFramer):
    kind = "tcp"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while len(self.buf) >= 7:
            length = _be16(self.buf, 4)
            if length < 2 or length > 260:
                # 头部不可信：整段作为异常帧交给用户看，避免死循环
                out.append(bytes(self.buf))
                self.buf.clear()
                break
            total = 6 + length
            if len(self.buf) < total:
                break
            out.append(bytes(self.buf[:total]))
            del self.buf[:total]
        return out


class TextFramer(BaseFramer):
    kind = "text"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            pos = self.buf.find(b"\n")
            if pos < 0:
                if len(self.buf) > 8192:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            line = bytes(self.buf[:pos + 1])
            del self.buf[:pos + 1]
            out.append(line)
        return out


class RawFramer(BaseFramer):
    kind = "raw"

    def feed(self, data: bytes) -> list[bytes]:
        self.buf.extend(data)
        out: list[bytes] = []
        while len(self.buf) > 4096:
            out.append(bytes(self.buf[:4096]))
            del self.buf[:4096]
        return out

    def _parse(self, final: bool) -> list[bytes]:
        return []


def _aibus_request_ok(data: bytes) -> bool:
    if len(data) < 8:
        return False
    if data[0] != data[1] or data[2] not in AIBUS_CMD_NAMES:
        return False
    addr = data[0] & 0x7F
    value = int.from_bytes(data[4:6], "little")
    expected = aibus_checksum(addr, data[2], data[3], value if data[2] == 0x43 else 0)
    return int.from_bytes(data[6:8], "little") == expected


class AibusFramer(BaseFramer):
    """宇电 AIBus：请求 8 字节（地址×2 + 命令 + 参数 + 值 + 校验），
    响应 10 字节（PV + SV + MV + 状态字 + 参数值 + 校验），响应本身不含地址。

    总线上可能只有响应，也可能同时回显请求；先按校验判定请求，再按校验
    反推地址判定响应，两者都不成立时向后寻找下一个可信帧头，避免持续错位。
    """

    kind = "aibus"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            if len(self.buf) >= 8 and _aibus_request_ok(self.buf):
                out.append(bytes(self.buf[:8]))
                del self.buf[:8]
                continue
            if len(self.buf) >= 10 and _aibus_response_addr(self.buf) is not None:
                out.append(bytes(self.buf[:10]))
                del self.buf[:10]
                continue
            if (
                len(self.buf) >= 8
                and self.buf[0] == self.buf[1]
                and self.buf[2] in AIBUS_CMD_NAMES
            ):
                # 校验失败的请求也按 8 字节切出来，保留整帧让用户看到错误
                out.append(bytes(self.buf[:8]))
                del self.buf[:8]
                continue
            if len(self.buf) >= 10:
                if final:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                else:
                    offset = self._resync_offset()
                    if offset > 0:
                        # 前面是坏帧/噪声：整段交给界面标错，然后从下一个可能的帧头继续
                        out.append(bytes(self.buf[:offset]))
                        del self.buf[:offset]
                        continue
                    out.append(bytes(self.buf[:10]))
                    del self.buf[:10]
                continue
            break
        return out

    def _resync_offset(self) -> int:
        """坏帧后向后找一个可信的请求或响应起点，避免持续错位。"""

        buf = self.buf
        limit = min(len(buf) - 7, 257)  # 一次最多向后找 256 字节，防止噪声拖慢界面
        for offset in range(1, limit):
            if _aibus_request_ok(buf[offset:offset + 8]):
                return offset
            if offset + 10 <= len(buf):
                addr = _aibus_response_addr(buf[offset:offset + 10])
                if addr is not None and addr <= 0x7F:
                    return offset
        return 0


class CompowayFFramer(BaseFramer):
    """CompoWay/F：STX 开头，ETX + 2 位 BCC + CR 结尾；BCC 由解码阶段校验。"""

    kind = "compoway"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            start = self.buf.find(b"\x02")
            if start < 0:
                if len(self.buf) > 512:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            if start > 0:
                out.append(bytes(self.buf[:start]))
                del self.buf[:start]
                continue
            etx = self.buf.find(b"\x03", 1)
            if etx < 0:
                if len(self.buf) > 1024:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            end = etx + 4  # ETX + 2 位 BCC + CR
            if len(self.buf) < end:
                break
            if self.buf[end - 1] != 0x0D:
                # 不是完整的 CompoWay/F 帧：丢掉当前 STX，继续向后找
                out.append(bytes(self.buf[:1]))
                del self.buf[:1]
                continue
            out.append(bytes(self.buf[:end]))
            del self.buf[:end]
        return out


class FinsFramer(BaseFramer):
    """FINS/TCP：'FINS' + 4 字节长度 + 4 字节命令 + 4 字节错误码 + 数据。"""

    kind = "fins"

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            if len(self.buf) < 4:
                break
            if not self.buf.startswith(b"FINS"):
                index = self.buf.find(b"FINS")
                if index < 0:
                    if len(self.buf) > 1024:
                        out.append(bytes(self.buf))
                        self.buf.clear()
                    break
                out.append(bytes(self.buf[:index]))
                del self.buf[:index]
                continue
            if len(self.buf) < 8:
                break
            length = _be32(self.buf, 4)
            if not 8 <= length <= 4096:
                # 头部不可信：逐字节丢弃，避免卡死
                out.append(bytes(self.buf[:1]))
                del self.buf[:1]
                continue
            total = 8 + length
            if len(self.buf) < total:
                break
            out.append(bytes(self.buf[:total]))
            del self.buf[:total]
        return out


class CanFramer(BaseFramer):
    """CAN / SLCAN：一行一帧，t/T/r/R/d/D 前缀，CR/LF 结尾。"""

    kind = "can"
    MAX_LINE = 192

    def _parse(self, final: bool) -> list[bytes]:
        out: list[bytes] = []
        while True:
            positions = [pos for pos in (self.buf.find(b"\r"), self.buf.find(b"\n")) if pos >= 0]
            if not positions:
                if len(self.buf) > self.MAX_LINE:
                    out.append(bytes(self.buf))
                    self.buf.clear()
                break
            end = min(positions)
            line = bytes(self.buf[:end + 1])
            del self.buf[:end + 1]
            if line.strip():
                out.append(line)
        return out


class AutoFramer(BaseFramer):
    """首包嗅探：FINS → CompoWay/F → 冒号 ASCII → RTU → MBAP。"""

    def __init__(self) -> None:
        super().__init__()
        self._inner: BaseFramer | None = None

    @property
    def kind(self) -> str:  # type: ignore[override]
        return self._inner.kind if self._inner is not None else "auto"

    def feed(self, data: bytes) -> list[bytes]:
        if self._inner is None:
            self.buf.extend(data)
            payload = bytes(self.buf)
            self.buf.clear()
            self._inner = self._choose(payload)
            return self._inner.feed(payload)
        return self._inner.feed(data)

    def flush(self) -> list[bytes]:
        if self._inner is None:
            frames = [bytes(self.buf)] if self.buf else []
            self.buf.clear()
            return frames
        return self._inner.flush()

    def buffered(self) -> int:
        return self._inner.buffered() if self._inner is not None else len(self.buf)

    def reset(self) -> None:
        super().reset()
        if self._inner is not None:
            self._inner.reset()
        self._inner = None

    @staticmethod
    def _choose(data: bytes) -> BaseFramer:
        if data.startswith(b"FINS"):
            return FinsFramer()
        if data.startswith(b":"):
            return ModbusAsciiFramer()
        # 先看是否已经是一帧完整且 CRC 正确的 RTU：避免把起始地址 0x0000
        # 的请求误判成 MBAP（两者前 6 字节可能完全相同）。
        for length in rtu_candidates(data):
            if length <= len(data) and crc_ok(data[:length]):
                return ModbusRtuFramer()
        if AutoFramer._looks_compoway(data):
            return CompowayFFramer()
        if AutoFramer._looks_can(data):
            return CanFramer()
        if len(data) >= 7 and data[2:4] == b"\x00\x00":
            length = _be16(data, 4)
            if 2 <= length <= 260 and len(data) >= 6 + length:
                return ModbusTcpFramer()
        return ModbusRtuFramer()

    @staticmethod
    def _looks_compoway(data: bytes) -> bool:
        if not data.startswith(b"\x02") or len(data) < 5:
            return False
        node = data[1:3]
        if not (node.isdigit() or node.lower() == b"xx"):
            return False
        # 第 4~5 字节是子地址或命令文本，CompoWay/F 只用 ASCII 十六进制
        return all(chr(byte) in "0123456789ABCDEFabcdef" for byte in data[3:5])

    @staticmethod
    def _looks_can(data: bytes) -> bool:
        line = data.split(b"\r", 1)[0].split(b"\n", 1)[0].strip()
        if len(line) < 5:
            return False
        prefix = line[0:1]
        if prefix not in b"tTrRdD":
            return False
        id_len = 8 if prefix in b"TRD" else 3
        if len(line) < id_len + 2:
            return False
        return all(chr(byte) in "0123456789ABCDEFabcdef" for byte in line[1:id_len + 2])


FRAMERS = {
    "auto": ("自动识别", AutoFramer),
    "modbus_rtu": ("Modbus RTU", ModbusRtuFramer),
    "modbus_ascii": ("Modbus ASCII", ModbusAsciiFramer),
    "modbus_tcp": ("Modbus TCP", ModbusTcpFramer),
    "aibus": ("宇电 AIBus", AibusFramer),
    "compoway": ("欧姆龙 CompoWay/F", CompowayFFramer),
    "fins": ("欧姆龙 FINS/TCP", FinsFramer),
    "can": ("CAN / SLCAN", CanFramer),
    "text": ("文本行", TextFramer),
    "raw": ("原始字节", RawFramer),
}


def make_framer(key: str) -> BaseFramer:
    _, cls = FRAMERS.get(key, FRAMERS["raw"])
    return cls()
