"""센서 인식 및 입력 장치 진단."""

from __future__ import annotations

import re

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult

# 태블릿에서 통상 기대되는 센서 (없다고 곧바로 불량은 아니므로 WARN 처리)
EXPECTED_SENSORS = {
    "accelerometer": "가속도 센서",
    "light": "조도 센서",
}

SENSOR_KOREAN = {
    "accelerometer": "가속도",
    "gyroscope": "자이로",
    "magnetic_field": "지자기",
    "light": "조도",
    "proximity": "근접",
    "pressure": "기압",
    "gravity": "중력",
    "linear_acceleration": "선형가속도",
    "rotation_vector": "회전벡터",
    "step_counter": "걸음수",
    "step_detector": "걸음감지",
    "significant_motion": "동작감지",
    "game_rotation_vector": "게임회전벡터",
    "orientation": "방향",
    "ambient_temperature": "주변온도",
    "relative_humidity": "습도",
    "hinge_angle": "힌지각도",
}


def parse_sensor_list(dump: str) -> tuple[dict[str, tuple[str, str]], int]:
    """dumpsys sensorservice 에서 ({짧은타입: (이름, 제조사)}, 등록 항목 수) 를 뽑는다.

    등록 항목 수는 WAKE_UP 변형까지 센 원본 줄 수라 dict 크기보다 크다.
    """
    # 'Sensor List:' 앞에는 활성 클라이언트 요약이 붙어 있어 같은 `0x..)` 형태로 시작한다.
    # 그대로 파싱하면 센서 이름이 오염되므로 목록 구간만 잘라 쓴다.
    listing = dump
    if "Sensor List:" in listing:
        listing = listing.split("Sensor List:", 1)[1]

    # 0x00000001) NAME | VENDOR | ver: N | type: android.sensor.xxx(N) | ...
    # 이름·제조사에 줄바꿈이 섞이지 않도록 [^|\n] 로 제한한다.
    pattern = re.compile(
        r"^\s*(?:0x[0-9a-fA-F]+\)|\d+\))\s*(?P<name>[^|\n]+)\|\s*(?P<vendor>[^|\n]+)\|"
        r"[^\n]*?type:\s*(?P<type>[\w.]+)",
        re.MULTILINE,
    )
    found: dict[str, tuple[str, str]] = {}
    total_entries = 0
    for match in pattern.finditer(listing):
        short = match.group("type").strip().rsplit(".", 1)[-1]
        name = match.group("name").strip()
        vendor = match.group("vendor").strip()
        total_entries += 1
        # 같은 센서의 WAKE_UP 변형이 원본 이름을 덮어쓰지 않도록 한다
        if short in found and ("WAKE" in name.upper() or "WAKE" in found[short][0].upper()):
            if "WAKE" in name.upper():
                continue
        found[short] = (name, vendor)

    if not found:
        # 구버전/변형 포맷 폴백 — type 문자열만 긁는다
        for match in re.finditer(r"android\.sensor\.(\w+)", listing):
            found.setdefault(match.group(1), ("-", "-"))
    return found, total_entries


def parse_dataflow(dump: str) -> tuple[list[str], bool]:
    """dumpsys sensorservice 에서 (구독 중인 센서 이름들, 최근 이벤트 유무)를 뽑는다.

    'Recent Sensor events:' 는 한 번이라도 이벤트를 낸 센서의 마지막 값을 담는다.
    구독자가 있는데 이 구간이 비어 있으면 그 센서는 값을 전혀 못 내고 있다는 뜻이다.
    """
    subscribed: list[str] = []
    if "Active sensors:" in dump:
        for line in dump.split("Active sensors:", 1)[1].splitlines():
            if line.startswith(("Socket Buffer", "WakeLock", "Mode ")):
                break
            if not line.strip():
                continue  # split 직후의 빈 줄에서 끊기면 안 된다
            match = re.match(
                r"\s*(?P<name>.+?)\s*\(handle=0x[0-9a-fA-F]+,\s*connections=(?P<n>\d+)\)",
                line,
            )
            if match and int(match.group("n")) > 0:
                subscribed.append(match.group("name"))

    recent = ""
    if "Recent Sensor events:" in dump:
        recent = dump.split("Recent Sensor events:", 1)[1].split("Active sensors:", 1)[0]
    return subscribed, bool(recent.strip())


def _rotation_sensor_state(adb: Adb, serial: str) -> tuple[bool | None, str]:
    """WindowOrientationListener 로 방향센서가 값을 내는지 교차 확인한다.

    반환 (정상 여부 — 판단 불가면 None, 표시용 설명).
    mProposedRotation 이 -1 이면 리스너가 켜진 뒤 회전값을 한 번도 못 받은 것이다.
    """
    dump = adb.shell(serial, "dumpsys window", timeout=25.0).stdout
    if "WindowOrientationListener" not in dump:
        return None, ""
    block = dump.split("WindowOrientationListener", 1)[1][:600]
    if "mEnabled=true" not in block:
        return None, "자동회전이 꺼져 있어 판정 보류"
    proposed = re.search(r"mProposedRotation=(-?\d+)", block)
    if not proposed:
        return None, ""
    if int(proposed.group(1)) >= 0:
        return True, "방향센서가 회전값을 보고함"
    return False, "리스너는 켜져 있는데 방향센서가 회전값을 한 번도 보고하지 않음"


class SensorListTest(DiagnosticTest):
    id = "sensor.list"
    name = "센서 인식 목록"
    category = Category.SENSOR
    description = "기기가 인식하고 있는 모든 센서와 제조사·타입을 조회합니다."
    timeout = 70.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        dump = adb.shell(serial, "dumpsys sensorservice", timeout=25.0)
        result.raw = dump.stdout

        if not dump.ok or not dump.stdout.strip():
            result.status = Status.ERROR
            result.summary = "센서 서비스 정보를 읽지 못했습니다."
            return result

        found, total_entries = parse_sensor_list(dump.stdout)

        if not found:
            result.status = Status.FAIL
            result.summary = "인식된 센서가 없습니다."
            result.advice = (
                "센서 IC 전원/I2C 라인 단선, 센서 허브 미동작이 의심됩니다.\n"
                "커널 로그 진단에서 i2c 오류를 함께 확인하세요."
            )
            return result

        # 표준 안드로이드 센서를 먼저, 제조사 전용 센서를 뒤에 표시한다
        standard = {k: v for k, v in found.items() if k in SENSOR_KOREAN}
        vendor_specific = {k: v for k, v in found.items() if k not in SENSOR_KOREAN}

        for short, (name, vendor) in sorted(standard.items()):
            result.add(SENSOR_KOREAN[short], f"{name} / {vendor}", Status.PASS)

        for short, (name, vendor) in sorted(vendor_specific.items()):
            result.add(short, f"{name} / {vendor}", Status.INFO, "제조사 전용 센서")

        # 필수 센서 누락 확인 — 미탑재와 고장을 구분할 수 없으므로 심각도를 나눈다
        for key, korean in EXPECTED_SENSORS.items():
            if key in found:
                continue
            if key == "accelerometer":
                result.add(
                    korean,
                    "인식 안 됨",
                    Status.WARN,
                    "가속도 센서는 대부분의 태블릿에 탑재됩니다 — 센서 IC와 I2C 라인을 점검하세요",
                )
            else:
                result.add(
                    korean,
                    "미탑재 또는 인식 안 됨",
                    Status.INFO,
                    "이 모델의 사양표에 있는 센서라면 센서 IC 점검이 필요합니다",
                )

        # --- 목록에 있다 ≠ 살아 있다 ------------------------------------------
        # HAL 에 등록만 되고 이벤트를 한 건도 못 내는 센서가 실제로 있다.
        # 실측(incar T2N / TO2311FB3414): 시스템이 방향센서를 계속 구독
        # 중인데 Recent Sensor events 가 0건이라 화면 자동회전이 안 됐다.
        # 그런데도 이 항목은 '목록에 이름이 있다'는 이유로 PASS 를 냈다.
        subscribed, has_events = parse_dataflow(dump.stdout)
        rotate_ok, rotate_detail = _rotation_sensor_state(adb, serial)

        if not subscribed:
            result.add(
                "센서 데이터 흐름",
                "확인 불가 (구독 중인 센서 없음)",
                Status.INFO,
                "화면 자동회전을 켜면 시스템이 방향센서를 구독합니다 — 켠 뒤 다시 검사하세요",
            )
        elif has_events:
            result.add(
                "센서 데이터 흐름", f"정상 ({len(subscribed)}개 구독 중)", Status.PASS
            )
        else:
            # 근거가 둘 다 일치할 때만 불량으로 단정한다. 한쪽만이면 재검 유도 —
            # 오진으로 없는 고장을 쫓게 만드는 쪽이 놓치는 쪽보다 비싸다.
            confirmed = rotate_ok is False
            result.add(
                "센서 데이터 흐름",
                f"이벤트 0건 — {', '.join(subscribed)}",
                Status.FAIL if confirmed else Status.WARN,
                "시스템이 센서를 구독 중인데 이벤트가 한 건도 오지 않습니다. "
                "등록만 되고 실제로는 죽은 센서입니다 — 센서 IC 전원, I2C 라인, "
                "센서허브 펌웨어를 점검하세요. 화면 자동회전이 안 되는 원인입니다."
                if confirmed
                else "센서 이벤트 기록이 비어 있습니다. 태블릿을 세워 기울인 뒤 "
                "다시 검사해서 그대로면 센서 불량입니다.",
            )

        if rotate_detail:
            result.add(
                "화면 자동회전",
                rotate_detail,
                Status.PASS if rotate_ok else Status.INFO,
            )

        result.status = result.worst()
        result.summary = (
            f"센서 {len(found)}종 인식됨 "
            f"(표준 {len(standard)}종 + 제조사 전용 {len(vendor_specific)}종, "
            f"등록 항목 {total_entries}개)"
        )
        if result.status is Status.FAIL:
            result.summary = "센서 인식은 되지만 데이터가 오지 않음 — 자동회전 불가"
            result.advice = (
                "센서 목록에 이름이 있어도 값을 못 내면 불량입니다.\n"
                "센서 IC 전원(VDD/VDDIO), I2C 풀업, 센서허브 펌웨어를 점검하세요."
            )
        return result


class InputDeviceTest(DiagnosticTest):
    id = "sensor.input"
    name = "입력 장치 인식"
    category = Category.SENSOR
    description = "터치 패널, 물리 버튼, 키패드 등 입력 장치의 커널 인식 여부를 확인합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        from ..input_stream import probe_input_devices

        result = TestResult()
        getevent = adb.shell(serial, "getevent -pl", timeout=20.0)
        # /proc/bus/input/devices 는 user 빌드에서 대부분 막혀 있으므로 보조 자료로만 쓴다
        devices = adb.read_file(serial, "/proc/bus/input/devices")
        result.raw = (getevent.stdout + "\n\n" + devices).strip()

        if not getevent.stdout.strip():
            result.status = Status.ERROR
            result.summary = "입력 장치 목록을 읽지 못했습니다."
            result.advice = "USB 디버깅 연결 상태를 확인하고 다시 시도해 주세요."
            return result

        touch_devices, key_devices = probe_input_devices(adb, serial, getevent.stdout)
        touch_found = bool(touch_devices)
        key_found = bool(key_devices)

        for device in touch_devices:
            result.add(
                "터치 패널",
                device.name or device.path,
                Status.PASS,
                f"{device.path} · 좌표 {device.max_x}×{device.max_y}",
            )

        for device in key_devices:
            keys = [k for k in device.keys if k.startswith("KEY_")]
            result.add(
                "버튼/키 장치",
                device.name or device.path,
                Status.PASS,
                f"{device.path} · {len(keys)}개 키",
            )

        # 그 외 입력 장치(진동모터, 잭 감지 등)도 목록에 남긴다
        known = {d.path for d in touch_devices} | {d.path for d in key_devices}
        for match in re.finditer(
            r"add device \d+:\s*(\S+)\s*\n\s*name:\s*\"([^\"]*)\"", getevent.stdout
        ):
            path, name = match.group(1), match.group(2)
            if path in known:
                continue
            result.add("기타 입력 장치", name or path, Status.INFO, path)

        # 멀티터치 슬롯 수
        if touch_devices:
            primary = touch_devices[0]
            result.add(
                "멀티터치 지원",
                f"{primary.max_slots} 포인트",
                Status.PASS,
                f"프로토콜 {'B' if primary.protocol_b else 'A'}",
            )

        # 진동 모터 (FF 이벤트를 내보내는 장치)
        if "FF_RUMBLE" in getevent.stdout or "vibrator" in getevent.stdout.lower():
            result.add("진동 모터", "인식됨", Status.PASS)

        if not touch_found:
            result.add(
                "터치 패널",
                "인식 안 됨",
                Status.FAIL,
                "터치 IC 미인식 — FPC 커넥터 접촉, 터치 IC 전원/I2C 라인 점검 필요",
            )
        if not key_found:
            result.add(
                "물리 버튼",
                "인식 안 됨",
                Status.WARN,
                "버튼 입력 장치가 별도로 잡히지 않았습니다 (기기에 따라 정상일 수 있음)",
            )

        result.status = result.worst()
        if result.status is Status.FAIL:
            result.summary = "입력 장치 인식 불량"
            result.advice = (
                "터치 FPC 커넥터를 재체결하고, 터치 IC 전원(VDD/VDDIO)과 I2C 풀업을 확인하세요."
            )
        else:
            result.summary = "입력 장치 정상 인식"
        return result


# --- 회전(가속도) 센서 실측 ---------------------------------------------------
# 2026-11-20 사용자: "자이로센서(회전센서)검사도 자동으로 되어야해".
# T2N 에는 자이로가 없다 — 센서는 가속도 + Device Orientation(가속도로 계산)뿐이고 화면 자동회전도
# 가속도로 돈다. Device Orientation 은 방향이 바뀔 때만 값을 내서, 놓인 기기에선 자동회전을 껐다 켜도
# 새 값이 안 온다(실측). 셸에서 가속도를 구독할 방법이 없어, 테스트 모드의 'gravity sensor test'
# 화면을 열어 그 앱이 구독하게 하고 dumpsys sensorservice 의 실제 값(약 50Hz)을 읽는다.
_ACCEL_BLOCK = re.compile(r"^Accelerometer[^\n]*: last \d+ events\n((?:[ \t]+\d+ \(ts=[^\n]*\n?)+)", re.M)
_ACCEL_EVENT = re.compile(r"ts=([\d.]+)[^)]*\)\s*(-?[\d.]+),\s*(-?[\d.]+),\s*(-?[\d.]+)")
GRAVITY = 9.81


def parse_accel_events(dump: str) -> list[tuple[float, float, float, float]]:
    """dumpsys sensorservice 의 가속도 최근 값 → [(ts, x, y, z)]."""
    block = _ACCEL_BLOCK.search(dump)
    if not block:
        return []
    return [tuple(float(v) for v in e.groups()) for e in _ACCEL_EVENT.finditer(block.group(1))]


def judge_accel(first: list, second: list) -> tuple[Status, str, str]:
    """두 번 읽은 가속도 값으로 (판정, 값, 설명). 1~2초 간격으로 읽는다."""
    if not second:
        return Status.FAIL, "값 없음", "센서 화면을 열었는데 가속도 값이 한 건도 오지 않습니다 — 센서 IC·I2C 점검"
    if first and second[-1][0] <= first[-1][0]:
        return Status.FAIL, "값 멈춤", "두 번 읽는 사이 새 값이 오지 않았습니다 — 센서가 멈췄습니다"
    if len({e[1:] for e in second}) == 1:
        return Status.FAIL, "값 고정", f"값이 {second[-1][1:]} 에서 전혀 안 움직입니다 — 살아 있는 센서는 잡음으로 늘 흔들립니다"
    mag = sum((x * x + y * y + z * z) ** 0.5 for _, x, y, z in second) / len(second)
    # 기준은 물리 상수(중력 9.81). ±20% 밖이면 보정 틀어짐·센서 이상.
    # 2026-11-20 T2N 실측: 05572 9.79 / 16246 8.91 (정상기 라벨 없음 — 16246 은 보정이 약간 틀어졌을 수 있음)
    if not GRAVITY * 0.8 <= mag <= GRAVITY * 1.2:
        return Status.WARN, f"중력 {mag:.2f} m/s²", "놓인 상태에서 9.81 근처여야 합니다 — 테스트 모드의 가속도 보정(Calibration) 후 재검"
    return Status.PASS, f"중력 {mag:.2f} m/s²", f"값 {len(second)}건 갱신 중, 기준 9.81"


class MotionSensorTest(DiagnosticTest):
    id = "sensor.motion"
    name = "회전(가속도) 센서"
    category = Category.SENSOR
    description = "테스트 모드의 중력센서 화면을 열어 가속도 값이 실제로 흐르는지, 중력이 9.81 근처인지 봅니다."
    timeout = 90.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        import time
        from .factory import open_item_test
        from .interactive import tap_text

        result = TestResult()
        if not open_item_test(adb, serial):
            result.status = Status.ERROR
            result.summary = "테스트 모드(Item Test)를 열지 못해 센서 값을 못 읽음"
            return result
        # 목록 맨 아래 항목이라 내비게이션 바에 걸린다 — 끝까지 내린 뒤 누른다
        adb.shell(serial, "input swipe 600 1400 600 400 300", timeout=10.0)
        time.sleep(1.0)
        if not tap_text(adb, serial, {"gravity sensor test", "g-sensor test", "gsensor test"}):
            result.status = Status.ERROR
            result.summary = "테스트 모드에 중력센서 항목이 없음"
            return result
        time.sleep(2.5)
        first = parse_accel_events(adb.shell(serial, "dumpsys sensorservice", timeout=25.0).stdout)
        time.sleep(1.5)
        raw = adb.shell(serial, "dumpsys sensorservice", timeout=25.0).stdout
        second = parse_accel_events(raw)
        result.raw = raw.split("Recent Sensor events:", 1)[-1][:3000]

        status, value, note = judge_accel(first, second)
        result.add("가속도 값", value, status, note)

        # 이 화면은 BACK 이 안 먹고 Pass/Fail 로만 나간다(실측). 우리 판정대로 눌러 두면 품질팀이 Item Test
        # 목록에서 색으로 본다. 좌표는 논리 화면 기준 Pass=왼쪽 아래, Fail=오른쪽 아래 (T2N 1200x1920 실측).
        size = re.search(r"(\d+)x(\d+)", adb.shell(serial, "wm size", timeout=10.0).stdout)
        w, h = (int(size.group(1)), int(size.group(2))) if size else (1200, 1920)
        x = w * 0.09 if status is Status.PASS else w * 0.91
        adb.shell(serial, f"input tap {int(x)} {int(h * 0.90)}", timeout=10.0)
        time.sleep(1.5)
        if "sensor" in adb.shell(serial, "dumpsys window | grep mCurrentFocus", timeout=15.0).stdout.lower():
            result.add("테스트 모드 기록", "Pass/Fail 버튼을 못 누름", Status.INFO, "중력센서 화면이 남아 있을 수 있습니다")

        result.status = result.worst()
        result.summary = (f"회전 센서 정상 — {value}" if status is Status.PASS else f"회전 센서 이상 — {value}")
        return result
