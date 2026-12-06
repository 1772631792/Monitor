"""帧数据模型与显示格式化。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

STATUS_LABELS = {
    "OK": "正常",
    "CRC": "CRC 错",
    "CHECK": "校验错",
    "TRUNC": "断帧",
    "NOISE": "噪声",
    "EXC": "异常",
    "TIMEOUT": "超时",
    "SENT": "已发送",
}

ERROR_STATUSES = {"CRC", "CHECK", "TRUNC", "NOISE", "TIMEOUT"}

ROLE_LABELS = {"REQ": "请求", "RSP": "响应", "?": "—"}

FUNC_NAMES = {
    1: "读线圈",
    2: "读离散输入",
    3: "读保持寄存器",
    4: "读输入寄存器",
    5: "写单线圈",
    6: "写单寄存器",
    8: "诊断",
    15: "写多线圈",
    16: "写多寄存器",
    23: "读写多寄存器",
    43: "读设备标识",
}

FUNC_SHORT = {
    1: "读线圈",
    2: "读离散",
    3: "读保持",
    4: "读输入",
    5: "写线圈",
    6: "写保持",
    8: "诊断",
    15: "写线圈",
    16: "写保持",
    23: "读写",
    43: "读标识",
}

EXC_NAMES = {
    1: "非法功能",
    2: "非法数据地址",
    3: "非法数据值",
    4: "从站故障",
    5: "确认",
    6: "从站忙",
    8: "存储奇偶错",
    10: "网关路径不可用",
    11: "网关目标无响应",
}

AIBUS_CMD_NAMES = {
    0x52: "读",
    0x43: "写",
}

AIBUS_PARAM_NAMES = {
    0x00: "SV/程序段",
    0x01: "上限报警",
    0x02: "下限报警",
    0x03: "偏差上限",
    0x04: "偏差下限",
    0x05: "报警回差",
    0x06: "控制方式",
}

AIBUS_STATUS_BITS = {
    0: "上限报警",
    1: "下限报警",
    2: "正偏差报警",
    3: "负偏差报警",
    4: "输入超量程",
    5: "AL1",
    6: "AL2 / 状态字B",
}


@dataclass(slots=True)
class Frame:
    """一帧报文。字段由协议解析器填充，之后由时序分析器补充周期/配对信息。"""

    index: int
    ts: float
    raw: bytes
    direction: str = "RX"
    role: str = "?"
    addr: int | None = None
    func: int | None = None
    param: int | None = None
    status: str = "OK"
    summary: str = ""
    group_key: str = ""
    group_label: str = ""
    protocol: str = ""
    dt_ms: float | None = None
    period_ms: float | None = None
    pair_ms: float | None = None
    pair_text: str = ""
    ambiguous: bool = False
    fields: list[tuple[str, str]] = field(default_factory=list)
    note: str = ""
    marked: bool = False
    mark_note: str = ""
    time_cache: str = ""
    search_cache: str = ""
    search_dynamic: str = ""

    @property
    def is_error(self) -> bool:
        return self.status in ERROR_STATUSES or self.status == "EXC"

    @property
    def role_text(self) -> str:
        if self.direction == "TX":
            return "发送"
        return ROLE_LABELS.get(self.role, "—")

    @property
    def status_text(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)

    @property
    def time_text(self) -> str:
        if not self.time_cache:
            local = time.localtime(self.ts)
            self.time_cache = time.strftime("%H:%M:%S", local) + f".{int((self.ts % 1) * 1000):03d}"
        return self.time_cache

    def build_search_cache(self) -> None:
        """预生成静态检索串：过滤时不再逐行格式化时间与 HEX。"""

        addr = f"{self.addr:02X}" if self.addr is not None else "--"
        func = f"{self.func:02X}" if self.func is not None else "--"
        self.search_cache = (
            f"{self.index} {self.time_text} "
            f"{self.addr} 0x{addr} {self.func} 0x{func} "
            f"{self.summary} {self.raw.hex()}"
        ).lower()

    def rebuild_dynamic(self) -> None:
        """角色、状态、配对和分组名会随分析变化，变化时再更新检索串。"""

        self.search_dynamic = (
            f"{self.role_text} {self.status_text} {self.status} "
            f"{self.pair_text} {self.group_label}"
        ).lower()

    @property
    def hex_text(self) -> str:
        return self.raw.hex(" ").upper()

    @property
    def short_hex(self) -> str:
        text = self.hex_text
        return text if len(text) <= 60 else text[:57] + " ..."


def fmt_ms(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "—"
    if value >= 1000:
        return f"{value / 1000:.2f}s"
    return f"{value:.{digits}f}"


def hexdump(raw: bytes, width: int = 16) -> str:
    lines = []
    for offset in range(0, len(raw), width):
        chunk = raw[offset:offset + width]
        hex_part = " ".join(f"{b:02X}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"{offset:04X}  {hex_part:<{width * 3}}  {ascii_part}")
    return "\n".join(lines)
