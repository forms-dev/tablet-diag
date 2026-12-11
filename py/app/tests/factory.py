"""제조사(ODM) 공장 테스트 도구 진입.

계산기 비밀코드를 외우지 않아도 되도록, 기기에 설치된 공장 테스트 앱을 찾아
검사 창에서 바로 실행한다. 이 프로그램이 못 보는 영역(DRAM 검증, 장시간 에이징,
카메라 보정)을 공장 앱이 담당한다.

SECRET_CODE 브로드캐스트 수신자는 등록되어 있지 않고(실측: ITAB X40L Plus),
계산기 코드는 계산기 앱 내부에 하드코딩되어 있다. 그래서 액티비티를 직접 띄운다.
com.sprd.validationtools 는 액티비티가 없고 브로드캐스트 수신자만 있어
여기서는 열 수 없다 — 그것만 계산기 코드로 들어가야 한다.
"""

from __future__ import annotations

import time

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult
from .interactive import current_focus, tap_text

# (표시명, 패키지, 액티비티, 설명, 위험여부)
# 위험여부 True = NV/보정 데이터를 덮어쓰거나 기기를 장시간 점유하는 도구
FACTORY_APPS: list[tuple[str, str, str, str, bool]] = [
    # APK 분석 결과: libnative-lib.so 의 C++ CMemoryTest 가 posix_memalign 으로
    # 할당하고 Write()/Compare() 로 쓰기·대조하는 진짜 메모리 검사다.
    # 다만 mlock/madvise 호출이 없어 페이지가 zram 으로 밀릴 수 있다.
    ("DRAM 테스트", "com.example.lenovo.dramtest", ".MainActivity",
     "네이티브 쓰기·대조 방식의 실제 메모리 검사입니다. 다만 페이지 고정(mlock)을 "
     "하지 않아 zram(1.7GB)이 켜진 기기에서는 패턴이 압축돼 실제 셀을 거치지 않을 수 "
     "있고, userspace라 커널 예약 영역과 다른 앱이 쓰는 메모리는 검사되지 않습니다. "
     "PASS 는 '치명적 고장 없음'이지 '메모리 정상'이 아닙니다 — "
     "랜덤 재부팅·멈춤 증상이면 에이징 직후(고온)에 다시 돌리세요.", False),
    ("기기 정보", "com.sprd.engineermode", ".DeviceInfoActivity",
     "하드웨어 상세 정보 조회. 읽기 전용입니다.", False),
    ("에이징 시간 설정", "com.mediatek.factorymode", ".agingtest.AgingTimeSetting",
     "에이징 지속 시간을 확인·변경합니다. 시작 전에 먼저 확인하세요.", False),
    ("엔지니어 모드", "com.sprd.engineermode", ".EngineerModeActivity",
     "부품별 상세 진단. NV·보정 데이터를 덮어쓸 수 있습니다.", True),
    ("카메라 보정", "com.sprd.cameracalibration", ".ListItemTestActivity",
     "수리 후 카메라 보정. 기존 보정값을 덮어씁니다.", True),
    ("에이징(번인) 시작", "com.mediatek.factorymode", ".agingtest.AgingTestBegin",
     "재부팅 루프로 진입해 설정 시간 내내 부하를 겁니다. "
     "온도에 따라 나타나는 간헐 불량(BGA 크랙 등)을 끌어내는 용도입니다.", True),
]

# 계산기 테스트 모드(Unisoc 검사툴)는 액티비티가 없어 브로드캐스트로 띄운다.
# 계산기에 비밀코드를 치는 것과 같은 화면이 열린다 (2026-10-26 S2PRO ums512 실측).
TEST_MODE_PACKAGE = "com.sprd.validationtools"
TEST_MODE_CMD = (
    "am broadcast -a com.unisoc.action.UNISOC_SECRET_CODE -d unisoc_secret_code://83789 "
    "-n com.sprd.validationtools/.ValidationToolsBroadcastReceiver"
)


# 현장에서 계산기에 치는 테스트 모드 코드 (2026-11-19 사용자 제공).
CALCULATOR_CODE = "!^!^83789^!^!"


def _test_mode_up(adb: Adb, serial: str, left: str = "", seconds: int = 6) -> bool:
    """테스트 모드 화면이 올라왔는지. left 를 주면 '그 앱(계산기)에서 다른 화면으로 넘어감'도 성공으로 본다
    — 계산기 코드가 여는 앱 패키지명이 펌웨어마다 다를 수 있어서."""
    for _ in range(seconds):
        time.sleep(1.0)
        focus = current_focus(adb, serial)
        if focus == TEST_MODE_PACKAGE or (left and focus and focus != left):
            return True
    return False


def open_test_mode(adb: Adb, serial: str) -> bool:
    """테스트 모드를 띄우고 화면에 실제로 올라왔는지 확인한다.

    1) 계산기 앱을 열고 CALCULATOR_CODE 입력 (현장에서 쓰는 정식 진입 경로)
    2) 안 되면 브로드캐스트 (S2PRO 실측 성공, 실패해도 조용하므로 화면으로 확인)
    """
    calc = adb.shell(serial, "pm list packages | grep -i calc", timeout=15.0).stdout
    packages = [line.split(":", 1)[1].strip() for line in calc.splitlines() if ":" in line]
    if packages:
        # monkey 는 기기에 따라 32초씩 걸려(2026-11-20 TN2511TT05572 실측) 계산기가 뜨기 전에 코드가 들어간다.
        # 실행 화면을 직접 찾아 am start -W(뜰 때까지 기다림)로 연다. 못 찾을 때만 monkey.
        launcher = adb.shell(
            serial, f"cmd package resolve-activity --brief -c android.intent.category.LAUNCHER {packages[0]}",
            timeout=15.0).stdout.strip().splitlines()
        if launcher and "/" in launcher[-1]:
            adb.shell(serial, f"am start -W -n {launcher[-1].strip()}", timeout=20.0)
        else:
            adb.shell(serial, f"monkey -p {packages[0]} -c android.intent.category.LAUNCHER 1", timeout=40.0)
        for _ in range(10):  # 계산기가 실제로 앞에 올 때까지 — 아니면 코드가 허공에 들어간다
            if current_focus(adb, serial) == packages[0]:
                break
            time.sleep(1.0)
        time.sleep(1.0)
        # 계산기는 지난번 입력을 그대로 들고 있다 — 지우지 않으면 코드가 이어 붙어 매번 두 번째에
        # 실패한다 (2026-11-19 실측: 화면에 '!^!^83,789^!^!!^!^83,789^!^!'). 끝으로 가서 다 지운다.
        adb.shell(serial, "input keyevent KEYCODE_MOVE_END " + "KEYCODE_DEL " * 60, timeout=20.0)
        adb.shell(serial, f"input text '{CALCULATOR_CODE}'", timeout=15.0)
        if _test_mode_up(adb, serial, left=packages[0]):
            return True
        adb.shell(serial, "input keyevent KEYCODE_BACK", timeout=10.0)  # 계산기 닫고 다음 경로로
    adb.shell(serial, TEST_MODE_CMD, timeout=20.0)
    return _test_mode_up(adb, serial)


def open_item_test(adb: Adb, serial: str) -> bool:
    """진단이 끝난 뒤 태블릿을 테스트 모드의 'Item Test' 화면에 세워 둔다 (2026-11-19 사용자 요청)."""
    if not open_test_mode(adb, serial):
        return False
    time.sleep(1.0)
    # 테스트 모드는 지난번 화면으로 되살아난다 — 이미 Item Test 목록이면 누를 버튼이 없다
    if not _on_item_list(adb, serial):
        tap_text(adb, serial, {"item test"})
        time.sleep(1.5)
    return _on_item_list(adb, serial)


def _on_item_list(adb: Adb, serial: str) -> bool:
    focus = adb.shell(serial, "dumpsys window | grep mCurrentFocus", timeout=15.0).stdout
    return "ListItemTestActivity" in focus


def installed_packages(raw: str) -> set[str]:
    """pm list packages 출력에서 패키지명만 뽑는다."""
    return {
        line.split(":", 1)[1].strip()
        for line in raw.splitlines()
        if line.startswith("package:") and ":" in line
    }


def available_tools(packages: set[str]) -> list[tuple[str, str, str, str, bool]]:
    return [tool for tool in FACTORY_APPS if tool[1] in packages]


class FactoryToolsTest(DiagnosticTest):
    id = "system.factory"
    name = "제조사 공장 테스트 도구"
    category = Category.SYSTEM
    description = (
        "기기에 설치된 ODM 공장 테스트 앱(DRAM 테스트, 에이징, 엔지니어 모드 등)을 "
        "찾아 검사 창에서 바로 실행합니다. 계산기 비밀코드가 필요 없습니다."
    )
    interactive = True
    timeout = 40.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw = adb.shell(serial, "pm list packages", timeout=30.0)
        result.raw = raw.stdout
        packages = installed_packages(raw.stdout)

        if not packages:
            result.status = Status.ERROR
            result.summary = "설치된 패키지 목록을 읽지 못했습니다."
            return result

        tools = available_tools(packages)
        for label, package, _activity, note, risky in tools:
            result.add(
                label,
                "실행 가능",
                Status.WARN if risky else Status.INFO,
                (("주의 — " if risky else "") + note + f"\n{package}"),
            )

        if TEST_MODE_PACKAGE in packages:
            result.add(
                "테스트 모드 (계산기 코드 메뉴)", "자동 진입 가능", Status.INFO,
                "Unisoc 검사툴 (LCD·터치·스피커 등) — 검사 창의 버튼으로 바로 엽니다",
            )

        if not tools and TEST_MODE_PACKAGE not in packages:
            result.status = Status.INFO
            result.summary = "이 기기에는 알려진 공장 테스트 앱이 없습니다."
            return result

        # 이 항목은 판정이 아니라 진입 수단이다. WARN 이 섞여도 불량이 아니다.
        result.status = Status.INFO
        result.summary = (
            f"공장 테스트 도구 {len(tools)}개 사용 가능 — "
            "'검사 시작'을 누르면 실행 창이 열립니다."
        )
        result.advice = (
            "공장 도구는 이 프로그램보다 깊지만 결과가 리포트로 남지 않습니다.\n"
            "반드시 이 프로그램으로 먼저 진단해 이력과 수치를 확보한 뒤 사용하세요.\n"
            "특히 초기화·초설정이 포함된 도구는 부팅 이력과 크래시 기록을 지웁니다."
        )
        return result
