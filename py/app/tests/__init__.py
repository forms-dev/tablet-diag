"""진단 항목 레지스트리."""

from __future__ import annotations

from .base import Category, DiagnosticTest, Finding, Status, TestResult
from .basic import DeviceInfoTest, RootAccessTest
from .connectivity import BluetoothTest, GpsTest, WifiTest
from .display import DisplayInfoTest
from .interactive import SpeakerTest
from .media import AudioTest, CameraTest
from .power import ChargingPortTest, ThermalTest
from .sensors import InputDeviceTest, MotionSensorTest, SensorListTest
from .system import KernelLogTest, RuntimeTest, StorageTest

#: 실행 순서. 2026-11-19 사용자 결정: 액정(화면 패턴·터치)·물리 버튼은 품질팀이 직접 보고,
#: 공장 도구 창은 진단 끝에 Item Test 화면으로 자동 진입하므로 빠졌다. 앱에서 누를 게 없어야 한다.
ALL_TESTS: list[DiagnosticTest] = [
    # 기본 정보
    DeviceInfoTest(),
    RootAccessTest(),
    # 화면·터치
    DisplayInfoTest(),
    # 카메라·오디오
    CameraTest(),
    AudioTest(),
    # 센서·버튼
    SensorListTest(),
    InputDeviceTest(),
    # 통신·전원
    # BatteryTest() — 2026-11-19 사용자: "배터리 항목은 나중에, 지금은 다 논배터리 모델".
    # 배터리 모델(S2·S2PRO)을 다시 검사할 때 이 줄을 되살린다 (판별: power.batteryless_model).
    ChargingPortTest(),
    ThermalTest(),
    # ThermalLoadTest() — 2026-11-20 사용자: "발열 스로틀링 부하시험 없애줄래 오래걸린다" (2분 부하).
    # 되살릴 때는 ThermalTest 바로 뒤에 둔다 — 유휴 온도를 먼저 재야 유휴값이 오염되지 않는다.
    WifiTest(),
    BluetoothTest(),
    GpsTest(),
    # 저장소·시스템
    StorageTest(),
    KernelLogTest(),
    RuntimeTest(),
    # 화면을 쓰는 항목(테스트 모드 중력센서 → 소리)은 뒤로 모은다
    MotionSensorTest(),
    # 소리는 맨 끝 — 앞 항목이 도는 동안 품질팀이 다른 일을 하다가 끝무렵에 듣게
    SpeakerTest(),
]

TESTS_BY_ID: dict[str, DiagnosticTest] = {t.id: t for t in ALL_TESTS}

#: 카테고리 표시 순서
CATEGORY_ORDER: list[Category] = [
    Category.BASIC,
    Category.DISPLAY,
    Category.MEDIA,
    Category.SENSOR,
    Category.RADIO,
    Category.SYSTEM,
]


def tests_in(category: Category) -> list[DiagnosticTest]:
    return [t for t in ALL_TESTS if t.category is category]


__all__ = [
    "ALL_TESTS",
    "TESTS_BY_ID",
    "CATEGORY_ORDER",
    "Category",
    "DiagnosticTest",
    "Finding",
    "Status",
    "TestResult",
    "tests_in",
]
