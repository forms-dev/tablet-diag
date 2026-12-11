"""진단 항목 공통 정의."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ..adb import Adb


class Status(str, Enum):
    PASS = "PASS"        # 정상
    FAIL = "FAIL"        # 불량
    WARN = "WARN"        # 주의 (열화, 경고 수준)
    INFO = "INFO"        # 정보 (합불 판정 대상 아님)
    SKIP = "SKIP"        # 검사 불가 (권한/미지원)
    ERROR = "ERROR"      # 검사 중 오류

    @property
    def korean(self) -> str:
        return {
            Status.PASS: "정상",
            Status.FAIL: "불량",
            Status.WARN: "주의",
            Status.INFO: "정보",
            Status.SKIP: "검사불가",
            Status.ERROR: "오류",
        }[self]

    @property
    def color(self) -> str:
        return {
            Status.PASS: "#2e9e5b",
            Status.FAIL: "#d93838",
            Status.WARN: "#d98a00",
            Status.INFO: "#5a6b7d",
            Status.SKIP: "#8b95a1",
            Status.ERROR: "#a83232",
        }[self]


class Category(str, Enum):
    BASIC = "기본 정보"
    DISPLAY = "화면·터치"
    MEDIA = "카메라·오디오"
    SENSOR = "센서·버튼"
    RADIO = "통신·전원"
    SYSTEM = "저장소·시스템"


@dataclass
class Finding:
    """진단 결과 안의 개별 항목 한 줄."""

    label: str
    value: str
    status: Status = Status.INFO
    note: str = ""


@dataclass
class TestResult:
    status: Status = Status.INFO
    summary: str = ""
    findings: list[Finding] = field(default_factory=list)
    raw: str = ""          # 원본 출력 (문제 추적용)
    advice: str = ""       # 불량일 때 점검 가이드

    def add(
        self,
        label: str,
        value: object,
        status: Status = Status.INFO,
        note: str = "",
    ) -> None:
        self.findings.append(Finding(label, str(value), status, note))

    def worst(self) -> Status:
        """하위 항목 중 가장 나쁜 상태를 계산한다.

        INFO는 '판정 대상이 아님'을 뜻하므로 PASS보다 뒤에 둔다.
        PASS가 하나라도 있으면 나머지가 INFO뿐일 때 PASS로 본다.
        """
        order = [Status.ERROR, Status.FAIL, Status.WARN, Status.SKIP, Status.PASS, Status.INFO]
        for candidate in order:
            if any(f.status is candidate for f in self.findings):
                return candidate
        return Status.INFO

    @property
    def has_problem(self) -> bool:
        return self.status in (Status.FAIL, Status.WARN, Status.ERROR)


class DiagnosticTest:
    """모든 진단 항목의 베이스 클래스.

    interactive=True 인 항목은 사용자 조작이 필요하므로 전용 창에서 실행된다.
    """

    id: str = ""
    name: str = ""
    category: Category = Category.BASIC
    description: str = ""
    interactive: bool = False
    timeout: float = 30.0

    def run(self, adb: Adb, serial: str) -> TestResult:  # pragma: no cover - 추상
        raise NotImplementedError


# ---------------------------------------------------------------- 파싱 도우미

def parse_kv_block(text: str, sep: str = "=") -> dict[str, str]:
    """`KEY=VALUE` 또는 `KEY: VALUE` 형태의 블록을 dict로 변환."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or sep not in line:
            continue
        key, _, value = line.partition(sep)
        result[key.strip()] = value.strip()
    return result


def to_int(value: str | None, default: int | None = None) -> int | None:
    if value is None:
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def to_float(value: str | None, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default
