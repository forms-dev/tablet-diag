"""카메라·오디오 진단."""

from __future__ import annotations

import re

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult, to_int


def parse_camera_count(dump: str) -> int | None:
    """dumpsys media.camera 에서 HAL 이 실제로 열거한 카메라 개수를 뽑는다.

    선언(pm feature)이 아니라 열거 결과다. 선언은 있는데 여기서 안 잡히면
    그 카메라가 죽은 것이다 (실측 TO2209FB215222N: 후면 미열거 = 확정 결함).
    """
    count_match = re.search(r"Number of camera devices:\s*(\d+)", dump)
    if count_match:
        return int(count_match.group(1))
    ids = set(re.findall(r"Camera\s+(\d+)\s+information", dump))
    ids |= set(re.findall(r"Device\s+(\d+)\s+information", dump))
    return len(ids) if ids else None


# 기종별 후면 카메라 실제 탑재 여부. **pm feature 선언은 못 믿는다.**
# T2N(U10PRO)은 후면 카메라가 물리적으로 없는데 ROM 이 android.hardware.camera 와
# camera.autofocus 를 선언한다 (TN2511TT13386 실측 + 사용자 확인, 2026-08-12).
# ODM ROM 이 여러 SKU 공용이라 그렇다. 선언만 믿으면 정상 T2N 이 전부 '주의'로 나온다.
# 센서에서 이미 겪은 함정과 같다 — S2 기준을 T2N 에 그대로 쓰면 없는 부품을 불량으로 잡는다.
REAR_CAMERA_BY_MODEL = {
    "T2N": False,            # S2 Pro — 후면 미탑재
    "U10PRO": False,         # 같은 기기의 device 명
    "ITAB X40L Plus": True,  # S2 — 후면 있어야 함 (사용자 확인 2026-08-06,
                             # TO2209FB215222N 후면 미열거를 결함으로 판정한 근거)
}


def expects_rear_camera(model: str, device: str = "") -> bool | None:
    """이 기종에 후면 카메라가 달려 있어야 하는지. 모르는 기종이면 None."""
    for key in (model.strip(), device.strip()):
        if key in REAR_CAMERA_BY_MODEL:
            return REAR_CAMERA_BY_MODEL[key]
    return None


class CameraTest(DiagnosticTest):
    id = "media.camera"
    name = "카메라 인식"
    category = Category.MEDIA
    description = "카메라 HAL이 인식한 카메라 개수, 방향, 해상도, 플래시를 확인합니다."
    timeout = 40.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        dump = adb.shell(serial, "dumpsys media.camera", timeout=30.0)
        features = adb.shell(serial, "pm list features | grep -i camera", timeout=15.0)
        result.raw = (dump.stdout + "\n\n" + features.stdout).strip()

        if not dump.stdout.strip() and not features.stdout.strip():
            result.status = Status.ERROR
            result.summary = "카메라 서비스 정보를 읽지 못했습니다."
            return result

        count = parse_camera_count(dump.stdout)

        if count is None:
            # 최후 폴백 — pm feature 로 존재만 확인
            has_any = "feature:android.hardware.camera" in features.stdout
            result.add(
                "카메라",
                "탑재 확인됨" if has_any else "인식 안 됨",
                Status.PASS if has_any else Status.FAIL,
            )
        else:
            expected_min = 1
            st = Status.PASS if count >= expected_min else Status.FAIL
            result.add(
                "인식된 카메라 수",
                f"{count} 개",
                st,
                "" if count >= expected_min else "카메라 미인식 — MIPI CSI 라인/커넥터/전원 점검 필요",
            )

        # 방향별 확인
        facings = re.findall(r"Facing:\s*(\w+)", dump.stdout)
        if not facings:
            # Android 11+ 포맷
            facings = re.findall(r"facing\s*=\s*(\w+)", dump.stdout, re.IGNORECASE)
        has_back = any(f.upper().startswith("BACK") for f in facings)
        has_front = any(f.upper().startswith("FRONT") for f in facings)

        # 펌웨어가 선언한 사양과 HAL이 실제 열거한 카메라를 대조한다.
        # 선언은 있는데 열거가 안 되면 그 카메라가 죽었다는 강한 신호다.
        declares_back = "feature:android.hardware.camera\n" in features.stdout + "\n"
        declares_front = "feature:android.hardware.camera.front" in features.stdout

        # 기종을 먼저 본다. 등록된 기종이면 ROM 선언보다 이쪽이 우선이다.
        rear_expected = expects_rear_camera(
            adb.getprop(serial, "ro.product.model"),
            adb.getprop(serial, "ro.product.device"),
        )
        if rear_expected is False:
            declares_back = False  # 선언이 틀린 기종 — 없는 부품을 불량으로 잡지 않는다
        elif rear_expected is True:
            declares_back = True

        if facings:
            if not has_back and rear_expected is False:
                back_note = "이 기종은 후면 카메라 미탑재 — 정상입니다"
            elif not has_back and rear_expected is None:
                back_note = (
                    "이 기종의 후면 카메라 탑재 여부가 등록돼 있지 않습니다. "
                    "펌웨어 선언은 이 플랫폼에서 틀린 사례가 있어 근거로 쓰지 않습니다 "
                    "— 실물 뒷면을 눈으로 확인하세요"
                )
            elif not has_back:
                back_note = (
                    "이 기종은 후면 카메라가 있어야 하는데 HAL이 열거하지 못했습니다 "
                    "— 모듈 커넥터/CSI 라인/전원을 점검하세요"
                )
            else:
                back_note = ""
            result.add(
                "후면 카메라",
                "인식됨" if has_back else ("미탑재 기종" if rear_expected is False
                                        else "인식 안 됨"),
                Status.PASS
                if has_back or rear_expected is False
                else (Status.WARN if rear_expected is True else Status.INFO),
                back_note,
            )
            result.add(
                "전면 카메라",
                "인식됨" if has_front else "인식 안 됨",
                Status.PASS
                if has_front
                else (Status.FAIL if declares_front else Status.INFO),
                ""
                if has_front
                else (
                    "펌웨어 선언과 달리 열거되지 않았습니다 — 모듈 커넥터/CSI 라인 점검"
                    if declares_front
                    else "이 모델은 전면 카메라 미탑재로 보입니다"
                ),
            )

        # 플래시
        has_flash = "feature:android.hardware.camera.flash" in features.stdout
        result.add("플래시", "탑재" if has_flash else "미탑재", Status.INFO)

        # 오토포커스
        # 오토포커스는 후면 모듈 기능이다. 후면이 없는 기종에서 이 선언은 ROM 공용의
        # 잔재라 그대로 찍으면 엔지니어에게 없는 부품을 있다고 알려주는 셈이 된다.
        if "camera.autofocus" in features.stdout and rear_expected is not False:
            result.add("오토포커스", "지원", Status.INFO)

        # 카메라 HAL 버전
        hal = re.search(r"Camera module (?:HAL )?API version:\s*(\S+)", dump.stdout)
        if hal:
            result.add("HAL 버전", hal.group(1), Status.INFO)

        # HAL 에러 흔적. 개수를 읽는다 — 문자열로 긁으면 안 된다.
        # dumpsys media.camera 는 에러가 없어도 "== Camera error traces (0): ==" 라는
        # 헤더를 찍는다. \bERROR\b 로 긁으면 정상 기기가 전부 '오류 흔적 발견'이 된다
        # (실측 TN2511TT13386: 8053줄 중 걸린 게 이 헤더 한 줄뿐).
        # 무선 모듈에서 이미 낸 오진과 같은 종류다.
        traces = re.search(r"Camera error traces\s*\((\d+)\)", dump.stdout)
        if traces is not None:
            count_errors = int(traces.group(1))
        else:
            # 이 포맷이 없는 빌드에서만 좁은 패턴으로 폴백한다
            count_errors = len(
                re.findall(r"failed to (?:open|connect)", dump.stdout, re.IGNORECASE)
            )
        if count_errors:
            result.add(
                "HAL 오류 로그",
                f"오류 {count_errors}건",
                Status.WARN,
                "카메라 HAL에서 오류가 보고되었습니다. 커널 로그 진단을 함께 확인하세요",
            )
        elif traces is not None:
            result.add("HAL 오류 로그", "오류 없음", Status.PASS)

        result.status = result.worst()
        found_text = f"{count}개 인식" if count is not None else "인식 상태 확인"
        if result.status is Status.FAIL:
            result.summary = "카메라 미인식"
            result.advice = (
                "카메라 FPC 커넥터 재체결, MIPI CSI 라인 단선, "
                "카메라 전원 레귤레이터(AVDD/DVDD/DOVDD)를 점검하세요."
            )
        elif result.status is Status.WARN:
            missing = []
            if declares_back and not has_back:
                missing.append("후면")
            if declares_front and not has_front:
                missing.append("전면")
            result.summary = (
                f"카메라 {found_text} — {', '.join(missing)} 카메라 확인 필요"
                if missing
                else f"카메라 {found_text} — 확인 필요"
            )
            result.advice = (
                "펌웨어 선언과 실제 열거 결과가 다릅니다.\n"
                "실물에 해당 카메라가 달려 있는지 먼저 확인하세요.\n"
                "달려 있는데 인식되지 않으면 FPC 커넥터·CSI 라인·모듈 전원을 점검합니다."
            )
        else:
            result.summary = f"카메라 {found_text} — 정상"
        return result


class AudioTest(DiagnosticTest):
    id = "media.audio"
    name = "오디오 장치 인식"
    category = Category.MEDIA
    description = "스피커·마이크·이어잭 등 오디오 경로가 인식되는지 확인합니다."
    timeout = 40.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        dump = adb.shell(serial, "dumpsys audio", timeout=30.0)
        flinger = adb.shell(serial, "dumpsys media.audio_flinger", timeout=30.0)
        # microphone 은 feature 이름에 'audio' 가 들어가지 않으므로 반드시 함께 걸러야 한다
        features = adb.shell(
            serial, "pm list features | grep -iE 'audio|microphone'", timeout=15.0
        )
        result.raw = "\n\n".join(
            x for x in (dump.stdout, flinger.stdout, features.stdout) if x.strip()
        )

        combined = dump.stdout + flinger.stdout
        if not combined.strip():
            result.status = Status.ERROR
            result.summary = "오디오 서비스 정보를 읽지 못했습니다."
            return result

        # --- 출력 장치 ---
        speaker = bool(re.search(r"SPEAKER|speaker", combined))
        result.add(
            "스피커 출력 경로",
            "인식됨" if speaker else "인식 안 됨",
            Status.PASS if speaker else Status.FAIL,
            "" if speaker else "스피커 출력 경로 미인식 — 코덱/앰프 IC 점검 필요",
        )

        # --- 입력 장치(마이크) ---
        mic = bool(re.search(r"BUILTIN_MIC|builtin_mic|\bMIC\b", combined))
        has_mic_feature = "android.hardware.microphone" in features.stdout
        mic_ok = mic or has_mic_feature
        result.add(
            "마이크 입력 경로",
            "인식됨" if mic_ok else "인식 안 됨",
            Status.PASS if mic_ok else Status.WARN,
            (
                "하드웨어 선언(android.hardware.microphone) 확인됨"
                if has_mic_feature and not mic
                else ""
            )
            if mic_ok
            else "마이크 경로 미인식 — 코덱 입력단/마이크 커넥터 점검",
        )

        # --- 이어폰 잭 ---
        jack_state = adb.read_file(serial, "/sys/class/switch/h2w/state").strip()
        if not jack_state:
            jack_state = adb.read_file(
                serial, "/sys/devices/virtual/switch/h2w/state"
            ).strip()

        if jack_state:
            plugged = jack_state != "0"
            result.add(
                "이어폰 잭",
                "삽입됨" if plugged else "미삽입 (정상 감지)",
                Status.PASS,
                "잭을 꽂았다 뺐을 때 값이 바뀌면 잭 감지 회로가 정상입니다",
            )
        else:
            # sysfs가 막힌 기기는 입력 장치 목록에서 잭 감지 스위치를 찾는다
            events = adb.shell(serial, "getevent -pl", timeout=20.0).stdout
            if "SW_HEADPHONE_INSERT" in events:
                name = "이어폰 잭"
                mic_sw = "SW_MICROPHONE_INSERT" in events
                result.add(
                    name,
                    "감지 회로 인식됨",
                    Status.PASS,
                    "4극(마이크) 감지 지원" if mic_sw else "",
                )
            elif "WIRED_HEADSET" in combined or "wired_headset" in combined:
                result.add("이어폰 잭", "경로 인식됨", Status.PASS)

        # --- 볼륨 상태 ---
        vol = re.search(r"- STREAM_MUSIC:.*?Current:.*?(\d+)", combined, re.DOTALL)
        if vol:
            result.add("미디어 볼륨", vol.group(1), Status.INFO)

        # 음소거 여부는 오진의 원인이 되므로 알려준다
        if re.search(r"Muted:\s*true|mMuted=true", combined):
            result.add(
                "음소거 상태",
                "음소거됨",
                Status.WARN,
                "소리 테스트 전에 음소거를 해제해야 오진을 막을 수 있습니다",
            )

        # --- 사운드 카드 ---
        cards = adb.read_file(serial, "/proc/asound/cards")
        if cards.strip():
            names = [
                line.strip() for line in cards.splitlines() if line.strip() and "]" in line
            ]
            if names:
                result.add("사운드 카드", names[0][:60], Status.PASS)
        elif not speaker:
            result.add(
                "사운드 카드",
                "인식 안 됨",
                Status.FAIL,
                "오디오 코덱이 커널에 등록되지 않았습니다 — 코덱 I2C/I2S 라인 점검",
            )

        result.status = result.worst()
        if result.status is Status.FAIL:
            result.summary = "오디오 경로 불량"
            result.advice = (
                "오디오 코덱 IC의 I2C 통신과 I2S 라인, 스피커 앰프 전원을 점검하세요.\n"
                "실제 소리 출력은 '스피커 소리 테스트' 항목에서 확인할 수 있습니다."
            )
        else:
            result.summary = "오디오 경로 정상 인식"
        return result
