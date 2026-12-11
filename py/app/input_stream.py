"""getevent 기반 실시간 입력 이벤트 캡처.

터치 패널과 물리 버튼의 raw 이벤트를 PC로 스트리밍해 실시간 시각화한다.
기기에 아무것도 설치하지 않고도 터치 데드존·끊김·고스트터치를 잡아낼 수 있다.

멀티터치 프로토콜 B(ABS_MT_SLOT 사용)를 기본으로 처리하고,
구형 프로토콜 A(SYN_MT_REPORT)도 함께 지원한다.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

from PySide6.QtCore import QThread, Signal

from .adb import Adb

# getevent -pl 의 축 정보 라인
_AXIS_RE = re.compile(
    r"(ABS_MT_POSITION_X|ABS_MT_POSITION_Y|ABS_X|ABS_Y|ABS_MT_SLOT|ABS_MT_TRACKING_ID|"
    r"ABS_MT_TOUCH_MAJOR|ABS_MT_PRESSURE|ABS_PRESSURE)\s*:\s*"
    r"value\s+(-?\d+),\s*min\s+(-?\d+),\s*max\s+(-?\d+)"
)
_ADD_DEVICE_RE = re.compile(r"add device \d+:\s*(\S+)")
_NAME_RE = re.compile(r'name:\s*"([^"]*)"')

# getevent -lt 스트림 라인
#   [   1234.5678] /dev/input/event2: EV_ABS  ABS_MT_POSITION_X  000001f4
_EVENT_RE = re.compile(
    r"^\[\s*(?P<time>[\d.]+)\]\s*(?P<dev>\S+):\s*(?P<type>\S+)\s+(?P<code>\S+)\s+(?P<value>\S+)"
)
# 타임스탬프 없는 형태도 허용
_EVENT_RE_NOTIME = re.compile(
    r"^(?P<dev>/dev/input/\S+):\s*(?P<type>\S+)\s+(?P<code>\S+)\s+(?P<value>\S+)"
)

BUTTON_LABELS = {
    "KEY_POWER": "전원 버튼",
    "KEY_VOLUMEUP": "볼륨 +",
    "KEY_VOLUMEDOWN": "볼륨 −",
    "KEY_HOME": "홈 버튼",
    "KEY_HOMEPAGE": "홈 버튼",
    "KEY_BACK": "뒤로 버튼",
    "KEY_MENU": "메뉴 버튼",
    "KEY_APPSELECT": "최근앱 버튼",
    "KEY_CAMERA": "카메라 버튼",
    "KEY_WAKEUP": "웨이크업",
    "BTN_TOUCH": "터치 접촉",
}


@dataclass
class TouchDevice:
    path: str
    name: str = ""
    min_x: int = 0
    max_x: int = 0
    min_y: int = 0
    max_y: int = 0
    max_slots: int = 1
    has_pressure: bool = False
    protocol_b: bool = False

    @property
    def width(self) -> int:
        return max(1, self.max_x - self.min_x)

    @property
    def height(self) -> int:
        return max(1, self.max_y - self.min_y)

    @property
    def valid(self) -> bool:
        return self.max_x > self.min_x and self.max_y > self.min_y


@dataclass
class KeyDevice:
    path: str
    name: str = ""
    keys: list[str] = field(default_factory=list)


@dataclass
class TouchPoint:
    slot: int
    x: int
    y: int
    pressure: int = 0
    active: bool = True


def _hex_int(value: str) -> int:
    """getevent 값은 보통 16진수. 부호 있는 32비트로 해석한다."""
    try:
        raw = int(value, 16)
    except ValueError:
        try:
            raw = int(value)
        except ValueError:
            return 0
    if raw >= 0x80000000:
        raw -= 0x100000000
    return raw


def probe_input_devices(
    adb: Adb, serial: str, raw: str | None = None
) -> tuple[list[TouchDevice], list[KeyDevice]]:
    """`getevent -pl` 을 파싱해 터치 장치와 키 장치를 찾는다.

    이미 받아둔 출력이 있으면 `raw`로 넘겨 중복 조회를 피할 수 있다.
    """
    out = raw if raw is not None else adb.shell(serial, "getevent -pl", timeout=25.0).stdout
    touch_devices: list[TouchDevice] = []
    key_devices: list[KeyDevice] = []

    # 장치별 블록으로 분할
    blocks: list[tuple[str, str]] = []
    current_path = ""
    current_lines: list[str] = []
    for line in out.splitlines():
        match = _ADD_DEVICE_RE.search(line)
        if match:
            if current_path:
                blocks.append((current_path, "\n".join(current_lines)))
            current_path = match.group(1)
            current_lines = []
        else:
            current_lines.append(line)
    if current_path:
        blocks.append((current_path, "\n".join(current_lines)))

    for path, body in blocks:
        name_match = _NAME_RE.search(body)
        name = name_match.group(1) if name_match else ""

        axes = {m.group(1): (int(m.group(3)), int(m.group(4))) for m in _AXIS_RE.finditer(body)}

        has_mt = "ABS_MT_POSITION_X" in axes and "ABS_MT_POSITION_Y" in axes
        has_st = "ABS_X" in axes and "ABS_Y" in axes

        if has_mt or has_st:
            if has_mt:
                min_x, max_x = axes["ABS_MT_POSITION_X"]
                min_y, max_y = axes["ABS_MT_POSITION_Y"]
            else:
                min_x, max_x = axes["ABS_X"]
                min_y, max_y = axes["ABS_Y"]

            slots = 1
            if "ABS_MT_SLOT" in axes:
                slots = axes["ABS_MT_SLOT"][1] + 1

            touch_devices.append(
                TouchDevice(
                    path=path,
                    name=name,
                    min_x=min_x,
                    max_x=max_x,
                    min_y=min_y,
                    max_y=max_y,
                    max_slots=max(1, slots),
                    has_pressure="ABS_MT_PRESSURE" in axes or "ABS_PRESSURE" in axes,
                    protocol_b="ABS_MT_SLOT" in axes,
                )
            )

        # 키 이벤트를 내보내는 장치
        keys = re.findall(r"(KEY_\w+|BTN_\w+)", body)
        if keys and not (has_mt or has_st):
            key_devices.append(KeyDevice(path=path, name=name, keys=sorted(set(keys))))
        elif keys and (has_mt or has_st):
            # 터치 장치가 BTN_TOUCH만 갖는 경우는 키 장치로 치지 않는다
            real_keys = [k for k in set(keys) if k.startswith("KEY_")]
            if real_keys:
                key_devices.append(KeyDevice(path=path, name=name, keys=sorted(real_keys)))

    # 화면 크기에 가까운(가장 해상도가 큰) 장치를 우선하도록 정렬
    touch_devices.sort(key=lambda d: d.width * d.height, reverse=True)
    return touch_devices, key_devices


class InputStreamThread(QThread):
    """getevent 출력을 지속적으로 읽어 신호로 내보내는 스레드."""

    touch_changed = Signal(list)      # list[TouchPoint] — 현재 눌린 점들
    touch_down = Signal(object)       # TouchPoint
    touch_up = Signal(int)            # slot
    key_event = Signal(str, bool)     # 키 이름, 눌림 여부
    failed = Signal(str)
    line_received = Signal(str)       # 원본 로그 (디버그 패널용)

    def __init__(
        self,
        adb: Adb,
        serial: str,
        touch: TouchDevice | None = None,
        watch_all: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._adb = adb
        self._serial = serial
        self._touch = touch
        self._watch_all = watch_all
        self._proc: subprocess.Popen | None = None
        self._stop = False

        # 상태
        self._slots: dict[int, TouchPoint] = {}
        self._current_slot = 0
        self._pending_a: list[TouchPoint] = []   # 프로토콜 A 누적 버퍼
        self._proto_a_x: int | None = None
        self._proto_a_y: int | None = None

    # ------------------------------------------------------------------
    def stop(self) -> None:
        self._stop = True
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    # ------------------------------------------------------------------
    def run(self) -> None:  # noqa: C901 - 이벤트 파싱 특성상 분기가 많다
        # 특정 장치만 볼지, 전체를 볼지 결정
        if self._watch_all or self._touch is None:
            command = "getevent -lt"
        else:
            command = f"getevent -lt {self._touch.path}"

        try:
            self._proc = self._adb.stream_popen(self._serial, command)
        except Exception as exc:  # pragma: no cover - 환경 의존
            self.failed.emit(f"입력 이벤트 캡처를 시작하지 못했습니다: {exc}")
            return

        assert self._proc.stdout is not None
        touch_path = self._touch.path if self._touch else None

        try:
            for line in self._proc.stdout:
                if self._stop:
                    break
                line = line.rstrip("\r\n")
                if not line:
                    continue

                match = _EVENT_RE.match(line) or _EVENT_RE_NOTIME.match(line)
                if not match:
                    continue

                dev = match.group("dev")
                etype = match.group("type")
                code = match.group("code")
                value = match.group("value")

                # 키 이벤트는 어느 장치든 받는다
                if etype == "EV_KEY":
                    if code.startswith("KEY_") or code == "BTN_TOUCH":
                        pressed = _hex_int(value) != 0
                        if code != "BTN_TOUCH":
                            self.key_event.emit(code, pressed)
                    continue

                # 터치는 지정된 장치만 (미지정 시 전부)
                if touch_path and dev != touch_path:
                    continue

                if etype == "EV_ABS":
                    self._handle_abs(code, value)
                elif etype == "EV_SYN":
                    if code == "SYN_REPORT":
                        self._emit_state()
                    elif code == "SYN_MT_REPORT":
                        self._flush_protocol_a()
        except Exception as exc:  # pragma: no cover - 스트림 종료 시 흔함
            if not self._stop:
                self.failed.emit(f"입력 스트림이 중단되었습니다: {exc}")
        finally:
            proc = self._proc
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass

    # ------------------------------------------------------------------
    def _handle_abs(self, code: str, value: str) -> None:
        raw = _hex_int(value)

        if code == "ABS_MT_SLOT":
            self._current_slot = raw
            return

        if code == "ABS_MT_TRACKING_ID":
            if raw == -1:
                # 손가락 뗌
                if self._current_slot in self._slots:
                    del self._slots[self._current_slot]
                    self.touch_up.emit(self._current_slot)
            else:
                point = self._slots.get(self._current_slot)
                if point is None:
                    self._slots[self._current_slot] = TouchPoint(self._current_slot, 0, 0)
            return

        if code in ("ABS_MT_POSITION_X", "ABS_X"):
            if code == "ABS_X" and not (self._touch and self._touch.protocol_b):
                self._proto_a_x = raw
            point = self._slots.setdefault(self._current_slot, TouchPoint(self._current_slot, 0, 0))
            point.x = raw
            return

        if code in ("ABS_MT_POSITION_Y", "ABS_Y"):
            if code == "ABS_Y" and not (self._touch and self._touch.protocol_b):
                self._proto_a_y = raw
            point = self._slots.setdefault(self._current_slot, TouchPoint(self._current_slot, 0, 0))
            point.y = raw
            return

        if code in ("ABS_MT_PRESSURE", "ABS_PRESSURE", "ABS_MT_TOUCH_MAJOR"):
            point = self._slots.get(self._current_slot)
            if point is not None:
                point.pressure = raw
            return

    def _flush_protocol_a(self) -> None:
        """프로토콜 A: SYN_MT_REPORT 마다 한 점이 확정된다."""
        if self._proto_a_x is None or self._proto_a_y is None:
            return
        slot = len(self._pending_a)
        self._pending_a.append(TouchPoint(slot, self._proto_a_x, self._proto_a_y))
        self._proto_a_x = None
        self._proto_a_y = None

    def _emit_state(self) -> None:
        if self._pending_a:
            points = list(self._pending_a)
            self._pending_a = []
            self.touch_changed.emit(points)
            return
        self.touch_changed.emit([
            TouchPoint(p.slot, p.x, p.y, p.pressure) for p in self._slots.values()
        ])
