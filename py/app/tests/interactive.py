"""사용자 조작이 필요한 대화형 진단 항목.

이 항목들은 전용 창에서 실행되며, run()은 사전 점검(장치 인식 여부)만 수행한다.
실제 판정은 각 대화 상자가 TestResult를 만들어 돌려준다.
"""

from __future__ import annotations

import math
import re
import struct
import tempfile
import threading
import time
import wave
from pathlib import Path

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult

# 기기에 임시로 올려두는 파일 위치 (검사 후 삭제한다)
REMOTE_DIR = "/sdcard/Download"
REMOTE_PREFIX = "tabletdiag_"


class TouchTest(DiagnosticTest):
    id = "display.touch"
    name = "터치 패널 검사"
    category = Category.DISPLAY
    description = (
        "태블릿 화면을 손가락으로 훑으면 PC 화면에 궤적이 실시간으로 그려집니다. "
        "데드존·끊김·고스트터치를 눈으로 확인할 수 있습니다."
    )
    interactive = True

    def run(self, adb: Adb, serial: str) -> TestResult:
        """사전 점검 — 터치 장치를 찾을 수 있는지 확인."""
        from ..input_stream import probe_input_devices

        result = TestResult()
        raw = adb.shell(serial, "getevent -pl", timeout=25.0).stdout
        touch_devices, _ = probe_input_devices(adb, serial, raw)
        result.raw = raw

        if not touch_devices:
            result.status = Status.FAIL
            result.summary = "터치 입력 장치를 찾지 못했습니다."
            result.add("터치 장치", "인식 안 됨", Status.FAIL)
            result.advice = (
                "터치 IC가 커널에 등록되지 않았습니다.\n"
                "터치 FPC 커넥터 재체결, 터치 IC 전원(VDD/VDDIO), I2C 라인을 점검하세요."
            )
            return result

        primary = touch_devices[0]
        result.add("터치 장치", f"{primary.name or '(이름 없음)'} — {primary.path}", Status.PASS)
        result.add("좌표 범위", f"X 0~{primary.max_x}, Y 0~{primary.max_y}", Status.PASS)
        result.add(
            "멀티터치",
            f"{primary.max_slots} 포인트 (프로토콜 {'B' if primary.protocol_b else 'A'})",
            Status.PASS,
        )
        result.add("압력 감지", "지원" if primary.has_pressure else "미지원", Status.INFO)

        result.status = Status.INFO
        result.summary = "터치 장치 인식됨 — '검사 시작'을 눌러 실제 터치를 확인하세요."
        return result


class ButtonTest(DiagnosticTest):
    id = "sensor.button"
    name = "물리 버튼 검사"
    category = Category.SENSOR
    description = "전원·볼륨 버튼을 하나씩 눌러 입력이 들어오는지 실시간으로 확인합니다."
    interactive = True

    def run(self, adb: Adb, serial: str) -> TestResult:
        from ..input_stream import BUTTON_LABELS, probe_input_devices

        result = TestResult()
        raw = adb.shell(serial, "getevent -pl", timeout=25.0).stdout
        _, key_devices = probe_input_devices(adb, serial, raw)
        result.raw = raw

        if not key_devices:
            result.status = Status.WARN
            result.summary = "키 입력 장치를 찾지 못했습니다."
            result.advice = "버튼 FPC 커넥터와 GPIO 라인을 점검하세요."
            return result

        all_keys: set[str] = set()
        for dev in key_devices:
            all_keys.update(dev.keys)
            result.add(dev.name or dev.path, f"{len(dev.keys)}개 키", Status.PASS)

        interesting = sorted(k for k in all_keys if k in BUTTON_LABELS)
        if interesting:
            result.add(
                "검사 가능한 버튼",
                ", ".join(BUTTON_LABELS[k] for k in interesting),
                Status.PASS,
            )

        result.status = Status.INFO
        result.summary = "키 장치 인식됨 — '검사 시작'을 눌러 버튼을 하나씩 눌러보세요."
        return result


class ScreenPatternTest(DiagnosticTest):
    id = "display.pattern"
    name = "화면 패턴 검사 (불량화소)"
    category = Category.DISPLAY
    description = (
        "단색·그라데이션 패턴을 태블릿 전체화면에 띄워 불량화소, 얼룩, "
        "색상 이상을 육안으로 확인합니다."
    )
    interactive = True

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()

        size = adb.shell(serial, "wm size", timeout=12.0).text
        result.raw = size
        result.add("화면 크기", size.replace("Physical size:", "").strip() or "확인 실패", Status.INFO)

        # 이미지를 열 수 있는 앱이 있는지 확인
        viewers = adb.shell(
            serial,
            "pm query-activities -a android.intent.action.VIEW -t image/png 2>/dev/null | grep -c packageName",
            timeout=20.0,
        ).text
        has_viewer = viewers.isdigit() and int(viewers) > 0
        if not has_viewer:
            # 구버전 폴백
            legacy = adb.shell(
                serial, "pm list packages | grep -iE 'gallery|photos|album'", timeout=15.0
            ).text
            has_viewer = bool(legacy.strip())

        result.add(
            "이미지 뷰어",
            "사용 가능" if has_viewer else "확인 안 됨",
            Status.PASS if has_viewer else Status.WARN,
            "" if has_viewer else "이미지 뷰어가 없으면 패턴을 띄울 수 없습니다. 수동 확인이 필요합니다",
        )

        result.status = Status.INFO
        result.summary = "'검사 시작'을 누르면 태블릿에 패턴이 표시됩니다."
        return result


TONE_STEPS: list[tuple[str, str, str]] = [
    ("left", "왼쪽 스피커", "왼쪽에서만 소리가 나야 합니다"),
    ("right", "오른쪽 스피커", "오른쪽에서만 소리가 나야 합니다"),
    ("both", "양쪽 동시", "양쪽에서 균등하게 나야 합니다"),
]

# 특정 볼륨·대역에서만 나는 노이즈 (2026-11-19 사용자 요청: 약하게/크게 했을 때 어떤
# 구간에서만 지지직거리는 개체가 있음). 판정은 사람 귀로 한다 — PC 마이크 분석은 주변
# 소음·기준값 문제로 보류.
NOISE_LEVELS = [("약", 0.25), ("중", 0.5), ("강", 1.0)]
NOISE_BANDS = [
    ("저음 200Hz", 200.0, None),
    ("중음 1kHz", 1000.0, None),
    ("고음 6kHz", 6000.0, None),
    ("스윕 100Hz→12kHz", 100.0, 12000.0),
]
# key -> (볼륨 비율, 시작 주파수, 끝 주파수). key 는 태블릿 Files 화면에 파일명으로 보인다 —
# 품질팀이 지금 어느 단계를 듣는지 태블릿만 보고 알 수 있게 영문으로 읽히게 짓는다.
NOISE_PARAMS: dict[str, tuple[float, float, float | None]] = {}
NOISE_STEPS: list[tuple[str, str, str]] = []
for _level, _fraction in NOISE_LEVELS:
    for _band, _f0, _f1 in NOISE_BANDS:
        _tag = "sweep" if _f1 else f"{int(_f0)}Hz"
        _key = f"vol{int(_fraction * 100)}_{_tag}"
        NOISE_PARAMS[_key] = (_fraction, _f0, _f1)
        NOISE_STEPS.append((_key, f"볼륨 {_level} · {_band}", "지지직·떨림·찢어짐 없이 깨끗해야 합니다"))

SPEAKER_STEPS = TONE_STEPS + NOISE_STEPS
SPEAKER_LOCK = threading.Lock()


class SpeakerTest(DiagnosticTest):
    id = "media.speaker"
    name = "스피커 소리 검사"
    category = Category.MEDIA
    description = (
        "좌·우·양쪽 테스트음에 이어 볼륨 약·중·강마다 저음·중음·고음·스윕을 자동으로 "
        "연속 재생합니다. 특정 볼륨·대역에서만 나는 노이즈는 옆에서 듣는 사람이 판정합니다."
    )
    # 2026-11-19 사용자 요청: 앱에서 누를 것이 없어야 한다 → 자동 연속 재생, 판정은 청취자(품질팀)
    timeout = 400.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        # 여러 대를 동시에 검사할 때 소리가 겹치면 어느 기기 노이즈인지 모른다 → 한 대씩 재생
        with SPEAKER_LOCK:
            return self._play_all(adb, serial)

    def _play_all(self, adb: Adb, serial: str) -> TestResult:
        """현장 방식(2026-11-19 사용자 지정): 설정 › 소리 › 미디어 볼륨 슬라이더를 움직여 미리듣기
        소리로 듣는다. 슬라이더를 약·중·강으로 짚고, 마지막에 약→강으로 천천히 쓸어 올린다."""
        result = TestResult()
        adb.shell(serial, "input keyevent KEYCODE_WAKEUP", timeout=10.0)
        adb.shell(serial, "input keyevent KEYCODE_HOME", timeout=10.0)
        xml, box = "", None
        for _ in range(3):
            # 설정이 이미 떠 있으면 그냥 'start' 는 새 화면 대신 보던 화면을 앞으로 가져온다
            # (2026-11-19 실측: 'brought to the front' → 슬라이더 못 찾음 불합격 2회).
            # --activity-clear-task 로 설정 태스크를 비우고 소리 화면을 새로 연다.
            adb.shell(serial, "am start --activity-clear-task -a android.settings.SOUND_SETTINGS",
                      timeout=15.0)
            time.sleep(2.5)
            adb.shell(serial, "uiautomator dump /sdcard/tabletdiag_ui.xml", timeout=20.0)
            xml = adb.shell(serial, "cat /sdcard/tabletdiag_ui.xml", timeout=10.0).stdout
            adb.shell(serial, "rm -f /sdcard/tabletdiag_ui.xml", timeout=10.0)
            box = find_media_slider(xml)
            if box is not None:
                break
        if box is None:
            adb.shell(serial, "input keyevent KEYCODE_HOME", timeout=10.0)
            result.status = Status.WARN
            result.summary = "설정 › 소리 화면에서 미디어 볼륨 슬라이더를 찾지 못했습니다"
            result.raw = xml
            return result

        x1, y1, x2, y2 = box
        y = (y1 + y2) // 2
        pad = (y2 - y1) // 2  # 트랙 양끝 여백 ≈ 썸 반지름

        def x_at(fraction: float) -> int:
            # 끝까지(1.0)는 트랙 밖을 짚어도 최대로 붙는다 — 여백 계산 오차로 24/25 에 서는 걸 막는다
            return x2 - 2 if fraction >= 1.0 else int(x1 + pad + fraction * (x2 - x1 - 2 * pad))

        levels: list[int] = []
        try:
            for label, fraction in NOISE_LEVELS:
                adb.shell(serial, f"input tap {x_at(fraction)} {y}", timeout=10.0)
                time.sleep(2.5)  # 미리듣기 소리 듣는 시간
                vol = read_music_volume(adb.shell(serial, "dumpsys audio", timeout=20.0).stdout)
                if vol:
                    levels.append(vol[0])
                result.add(f"미디어 볼륨 {label}", f"{vol[0]} / {vol[1]}" if vol else "확인 불가",
                           Status.INFO if vol else Status.WARN, "미리듣기 소리가 지지직·떨림 없이 깨끗해야 합니다")
            adb.shell(serial, f"input swipe {x_at(0.05)} {y} {x_at(1.0)} {y} 5000", timeout=20.0)
            time.sleep(1.5)
            result.add("미디어 볼륨 약→강 쓸어 올리기", "5초", Status.INFO,
                       "특정 볼륨 구간에서만 지지직거리는지 들으세요")
        finally:
            adb.shell(serial, "input keyevent KEYCODE_HOME", timeout=10.0)

        # 슬라이더를 짚었는데 볼륨이 안 따라왔으면 소리 검사를 한 게 아니다
        moved = len(levels) == len(NOISE_LEVELS) and levels == sorted(levels) and levels[0] < levels[-1]
        result.status = Status.INFO if moved else Status.WARN
        result.summary = (
            "설정 › 소리 › 미디어 볼륨 약·중·강 + 쓸어 올리기 재생 — 소리·노이즈 판정은 옆에서 들은 사람이 합니다"
            if moved else "미디어 볼륨 슬라이더 조작이 볼륨에 반영되지 않았습니다 — 수동 확인 필요"
        )
        result.advice = (
            "노이즈가 '강'에서만 → 앰프 클리핑·유닛 손상·케이스/나사 떨림. "
            "'약'에서만 → 앰프 전원·접지 노이즈.\n"
            "소리가 아예 안 나면 스피커 커넥터·앰프 IC 전원을 점검하세요."
        )
        return result


_SLIDER_NODE = re.compile(
    r'<node [^>]*?text="([^"]*)"[^>]*?class="([^"]+)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
)
_MEDIA_TITLES = {"media volume", "미디어 볼륨"}


def find_media_slider(xml: str) -> tuple[int, int, int, int] | None:
    """설정 › 소리 화면 덤프에서 '미디어 볼륨' 제목 바로 다음 SeekBar 의 좌표.
    (T2N 실측: 제목 TextView 다음에 android:id/seekbar 가 온다 — 알람·알림 볼륨도 같은 구조)"""
    seen_title = False
    for m in _SLIDER_NODE.finditer(xml):
        if m.group(1).strip().lower() in _MEDIA_TITLES:
            seen_title = True
        elif seen_title and m.group(2).endswith("SeekBar"):
            return tuple(int(m.group(i)) for i in range(3, 7))
    return None


# ---------------------------------------------------------------- 리소스 생성

def generate_tone_wav(
    path: Path,
    freq: float = 1000.0,
    seconds: float = 2.0,
    channel: str = "both",
    rate: int = 44100,
    freq_end: float | None = None,
) -> Path:
    """테스트음 WAV를 만든다. channel: left / right / both

    freq_end 를 주면 freq → freq_end 로 로그 스윕한다. 특정 대역에서만 떨리는
    스피커·인클로저 노이즈는 고정음 몇 개로는 비켜갈 수 있어서 쓸어 본다.
    """
    frames = int(rate * seconds)
    amplitude = 22000
    data = bytearray()
    fade = int(rate * 0.05)  # 클릭음 방지용 페이드
    ratio = math.log(freq_end / freq) if freq_end else 0.0

    for i in range(frames):
        t = i / rate
        if ratio:
            phase = 2 * math.pi * freq * seconds / ratio * (math.exp(t / seconds * ratio) - 1)
        else:
            phase = 2 * math.pi * freq * t
        value = math.sin(phase)
        # 앞뒤 페이드 인/아웃
        if i < fade:
            value *= i / fade
        elif i > frames - fade:
            value *= (frames - i) / fade
        sample = int(amplitude * value)
        left = sample if channel in ("left", "both") else 0
        right = sample if channel in ("right", "both") else 0
        data += struct.pack("<hh", left, right)

    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(bytes(data))
    return path


def make_temp_dir() -> Path:
    directory = Path(tempfile.gettempdir()) / "tablet-diag"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def push_and_open(
    adb: Adb,
    serial: str,
    local: Path,
    mime: str,
) -> tuple[bool, str]:
    """파일을 기기에 올리고 기본 앱으로 연다. (성공여부, 로그)"""
    remote = f"{REMOTE_DIR}/{REMOTE_PREFIX}{local.name}"
    log: list[str] = []

    push = adb.push(serial, str(local), remote, timeout=60.0)
    log.append(f"push: {push.stdout.strip() or push.stderr.strip()}")
    if not push.ok:
        return False, "\n".join(log)

    # 미디어 스캐너에 등록해야 content:// 로 열리는 기기가 있다
    scan = adb.shell(
        serial,
        f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{remote}",
        timeout=20.0,
    )
    log.append(f"scan: {scan.stdout.strip()}")

    open_cmd = (
        f"am start -a android.intent.action.VIEW "
        f'-d "file://{remote}" -t {mime} '
        f"--activity-clear-top --activity-no-history"
    )
    started = adb.shell(serial, open_cmd, timeout=25.0)
    log.append(f"start: {started.stdout.strip()} {started.stderr.strip()}")

    ok = "Error" not in started.stdout and "Exception" not in started.stdout
    if ok:
        time.sleep(2.0)
        if current_focus(adb, serial) == FILES_APP and pass_files_onboarding(adb, serial):
            # 안내를 넘긴 직후엔 파일이 안 열린 상태라 한 번 더 연다
            adb.shell(serial, open_cmd, timeout=25.0)
            log.append("files onboarding passed, reopened")
    return ok, "\n".join(log)


def current_focus(adb: Adb, serial: str) -> str:
    """현재 화면에 떠 있는 앱 패키지명을 돌려준다 (어떤 앱이 열렸는지 안내용)."""
    res = adb.shell(
        serial, "dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' | head -2", timeout=15.0
    )
    match = re.search(r"([a-zA-Z][\w.]+)/[\w.$]+", res.stdout)
    return match.group(1) if match else ""


FILES_APP = "com.google.android.apps.nbu.files"
_UI_NODE = re.compile(
    r'<node [^>]*?text="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
)
_ONBOARDING_WORDS = {"continue", "allow", "계속", "허용"}


def pass_files_onboarding(adb: Adb, serial: str, rounds: int = 3) -> int:
    """Files 앱 첫 실행 안내(Continue)·저장소 권한(허용)을 눌러 넘긴다. 누른 횟수를 돌려준다.

    T2N(TN2511TT16246, 2026-11-19) 실측: 재생 앱이 Files 뿐인데 첫 실행 안내에 막혀 소리가
    안 났다. 한 번 넘기면 그 뒤로는 wav 를 열자마자 자동 재생된다.
    """
    tapped = 0
    for _ in range(rounds):
        if not tap_text(adb, serial, _ONBOARDING_WORDS):
            break
        tapped += 1
        time.sleep(2.0)
    return tapped


def tap_text(adb: Adb, serial: str, words: set[str]) -> bool:
    """화면에서 글자가 words(소문자) 중 하나인 요소를 찾아 가운데를 누른다."""
    adb.shell(serial, "uiautomator dump /sdcard/tabletdiag_ui.xml", timeout=20.0)
    xml = adb.shell(serial, "cat /sdcard/tabletdiag_ui.xml", timeout=10.0).stdout
    adb.shell(serial, "rm -f /sdcard/tabletdiag_ui.xml", timeout=10.0)
    hit = next((m for m in _UI_NODE.finditer(xml) if m.group(1).strip().lower() in words), None)
    if hit is None:
        return False
    x1, y1, x2, y2 = (int(hit.group(i)) for i in range(2, 6))
    adb.shell(serial, f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}", timeout=10.0)
    return True


# 파일을 열었을 때 자동 재생되지 않는 앱들 — 조작 안내가 필요하다.
# Files(nbu.files)는 첫 실행 안내만 넘기면 자동 재생된다 → pass_files_onboarding()
NON_PLAYING_APPS = {
    "com.android.documentsui": "파일",
    "com.android.externalstorage": "파일",
}


def open_ringtone_picker(adb: Adb, serial: str) -> bool:
    """시스템 벨소리 선택기를 연다.

    벨소리를 탭하면 미리듣기가 스피커로 재생되므로,
    재생 가능한 앱이 없는 기기에서 소리 확인용 대체 수단이 된다.
    """
    res = adb.shell(
        serial,
        "am start -a android.intent.action.RINGTONE_PICKER "
        "--ez android.intent.extra.ringtone.SHOW_DEFAULT true",
        timeout=20.0,
    )
    return "Error" not in res.stdout and "Exception" not in res.stdout


def set_media_volume_max(adb: Adb, serial: str) -> None:
    """미디어 볼륨을 최대로 올린다."""
    adb.shell(serial, "media volume --stream 3 --set 15", timeout=15.0)
    for _ in range(10):
        adb.shell(serial, "input keyevent 24", timeout=6.0)


_MUSIC_BLOCK = re.compile(r"^- STREAM_MUSIC:\n((?:[ \t]+.*\n?)+)", re.MULTILINE)


def read_music_volume(dump: str) -> tuple[int, int] | None:
    """`dumpsys audio` 의 STREAM_MUSIC 블록에서 (현재값, 최대값).

    T2N(Android 11, TN2511TT16246) 실측: `cmd media_session volume --get` 은 아무것도 안 찍는다.
    최대값도 기종마다 다르다(T2N=25) — 15 로 가정하면 '강'이 60% 에 그친다.
    """
    block = _MUSIC_BLOCK.search(dump)
    if not block:
        return None
    current = re.search(r"streamVolume:\s*(\d+)", block.group(1))
    top = re.search(r"Max:\s*(\d+)", block.group(1))
    return (int(current.group(1)), int(top.group(1))) if current and top else None


def set_media_volume(adb: Adb, serial: str, fraction: float) -> tuple[int, int] | None:
    """미디어 볼륨을 최대의 fraction 으로 맞추고 (설정값, 최대값)을 돌려준다.

    Android 11 부터 `media` 셸 명령이 빠지고 `cmd media_session` 으로 옮겨져 둘 다 시도한다.
    다시 읽어서 맞았는지 확인한다 — 안 맞으면 None (사람이 버튼으로 맞추게 안내).
    """
    before = read_music_volume(adb.shell(serial, "dumpsys audio", timeout=20.0).stdout)
    if before is None:
        return None
    top = before[1]
    want = max(1, round(top * fraction))
    for tool in ("cmd media_session", "media"):
        adb.shell(serial, f"{tool} volume --stream 3 --set {want}", timeout=15.0)
        after = read_music_volume(adb.shell(serial, "dumpsys audio", timeout=20.0).stdout)
        if after and after[0] == want:
            return want, top
    return None


def cleanup_remote(adb: Adb, serial: str) -> None:
    """검사에 사용한 임시 파일을 기기에서 지운다."""
    adb.shell(serial, f"rm -f {REMOTE_DIR}/{REMOTE_PREFIX}*", timeout=20.0)
    adb.shell(
        serial,
        f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{REMOTE_DIR}",
        timeout=15.0,
    )
