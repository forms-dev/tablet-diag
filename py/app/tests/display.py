"""디스플레이 진단 (비대화형 항목).

실제 화면 표시 상태(불량화소·얼룩)는 육안 확인이 필요하므로
'화면 패턴 검사' 대화형 항목에서 다룬다. 여기서는 패널 인식과
프레임버퍼 출력 정상 여부를 확인한다.
"""

from __future__ import annotations

import re

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult, to_int


class DisplayInfoTest(DiagnosticTest):
    id = "display.info"
    name = "디스플레이 인식"
    category = Category.DISPLAY
    description = "패널 인식, 해상도, 주사율, 밝기 제어, 프레임버퍼 출력을 확인합니다."
    timeout = 45.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        # --- 해상도 / 밀도 ---
        size = adb.shell(serial, "wm size", timeout=12.0).text
        density = adb.shell(serial, "wm density", timeout=12.0).text
        raw.append(f"{size}\n{density}")

        physical = re.search(r"Physical size:\s*(\d+x\d+)", size)
        override = re.search(r"Override size:\s*(\d+x\d+)", size)
        if physical:
            value = physical.group(1)
            if override and override.group(1) != value:
                result.add(
                    "해상도",
                    f"{value} (현재 {override.group(1)}로 변경됨)",
                    Status.WARN,
                    "해상도가 임의로 변경되어 있습니다. `wm size reset`으로 복구할 수 있습니다",
                )
            else:
                result.add("해상도", value, Status.PASS)
        else:
            result.add("해상도", "읽기 실패", Status.WARN)

        dens = re.search(r"Physical density:\s*(\d+)", density)
        if dens:
            result.add("화면 밀도", f"{dens.group(1)} dpi", Status.INFO)

        # --- 주사율 / 패널 정보 ---
        dump = adb.shell(serial, "dumpsys display", timeout=30.0)
        raw.append(dump.stdout[:6000])

        fps = re.findall(r"fps=([\d.]+)", dump.stdout)
        if fps:
            unique = sorted({round(float(f)) for f in fps}, reverse=True)
            result.add("주사율", ", ".join(f"{f} Hz" for f in unique[:4]), Status.INFO)

        # 패널 상태
        state = re.search(r"mScreenState=(\w+)", dump.stdout)
        if state:
            on = state.group(1).upper() == "ON"
            result.add(
                "화면 전원",
                "켜짐" if on else "꺼짐",
                Status.PASS if on else Status.WARN,
                "" if on else "화면이 꺼져 있습니다. 전원 버튼을 눌러 켜주세요",
            )

        # --- 밝기 제어 ---
        brightness = adb.shell(serial, "settings get system screen_brightness", timeout=12.0).text
        raw.append(f"brightness: {brightness}")
        level = to_int(brightness)
        if level is not None:
            result.add("밝기 설정값", str(level), Status.PASS)
        else:
            result.add("밝기 설정값", brightness or "읽기 실패", Status.INFO)

        # 백라이트 하드웨어
        backlight = adb.shell(
            serial,
            "cat /sys/class/backlight/*/actual_brightness 2>/dev/null | head -1",
            timeout=12.0,
        ).text
        max_bl = adb.shell(
            serial,
            "cat /sys/class/backlight/*/max_brightness 2>/dev/null | head -1",
            timeout=12.0,
        ).text
        raw.append(f"backlight: {backlight}/{max_bl}")
        if backlight:
            actual = to_int(backlight)
            maximum = to_int(max_bl)
            if actual is not None and actual == 0:
                result.add(
                    "백라이트",
                    "0 (꺼짐)",
                    Status.WARN,
                    "화면이 켜져 있는데 백라이트가 0이면 백라이트 드라이버/LED 회로 점검 필요",
                )
            elif actual is not None:
                text = f"{actual}" + (f" / {maximum}" if maximum else "")
                result.add("백라이트", text, Status.PASS)

        # --- 프레임버퍼 출력 확인 ---
        # screencap이 정상 PNG를 돌려주면 GPU→디스플레이 파이프라인은 살아있다.
        png = adb.shell_binary(serial, "screencap -p", timeout=30.0)
        if png[:8] == b"\x89PNG\r\n\x1a\n":
            result.add(
                "프레임버퍼 출력",
                f"정상 ({len(png) // 1024} KB 캡처됨)",
                Status.PASS,
                "GPU와 디스플레이 파이프라인은 정상입니다. "
                "이 상태에서 화면이 안 보이면 패널/백라이트/DSI 라인 문제입니다",
            )
        else:
            result.add(
                "프레임버퍼 출력",
                "캡처 실패",
                Status.WARN,
                "화면 캡처가 차단된 화면(DRM 보호 등)이거나 그래픽 파이프라인 이상",
            )

        result.raw = "\n\n".join(r for r in raw if r.strip())
        result.status = result.worst()
        result.summary = (
            "디스플레이 정상 인식"
            if result.status in (Status.PASS, Status.INFO)
            else "디스플레이 확인 필요"
        )
        if result.status is Status.FAIL:
            result.advice = "LCD FPC 커넥터 재체결, MIPI DSI 라인, 패널 전원(VSP/VSN)을 점검하세요."
        return result
