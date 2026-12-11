"""기기 기본 정보 및 하드웨어 구성 확인."""

from __future__ import annotations

import re

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult, to_int

# 기종별 현재 최신 펌웨어 (2026-11-19 사용자 제공). 새 펌웨어가 나오면 여기만 고친다.
# 키 = 빌드 문자열 앞부분(계열). 같은 계열끼리만 날짜를 비교한다.
LATEST_FIRMWARE: dict[str, tuple[str, str]] = {
    "torder_S2N": ("S2N", "torder_S2N_P1C22316_R_20260909_V1.2.0"),
    "torder_T2N": ("S2PRO", "torder_T2N_P1C2X432_R_20260425_V1.2.0"),
    "T2N_gms": ("T2N", "T2N_gms_USER_OTA_20260814t22"),
}
_FW_DATE = re.compile(r"(20\d{6})")


def check_firmware(props: dict[str, str]) -> tuple[Status, str, str]:
    """(판정, 표시값, 설명). 빌드 문자열이 어느 prop 에 있는지 기종마다 달라 전부 훑는다."""
    preferred = [props.get(k, "") for k in ("ro.build.display.id", "ro.build.version.incremental")]
    # S2PRO 도 모델명이 T2N 으로 찍혀 모델명으로는 못 가른다. 시리얼 TN 접두 = T2N 기기이고
    # T2N 은 T2N_gms 계열이 정답이다 (2026-11-19 사용자 확인: TN2511TT16246 의
    # torder_T2N_..._20260610 은 날짜가 더 새도 '구버전').
    serialno = props.get("ro.serialno") or props.get("ro.boot.serialno") or ""
    if serialno.startswith("TN"):
        model, latest = LATEST_FIRMWARE["T2N_gms"]
        if not any(v.startswith("T2N_gms_") for v in preferred + list(props.values())):
            shown = props.get("ro.build.display.id") or "-"
            return Status.WARN, shown, f"T2N 기기인데 T2N 펌웨어가 아님 — 구버전, 업데이트 필요. 최신: {latest}"
    for value in preferred + list(props.values()):
        for family, (model, latest) in LATEST_FIRMWARE.items():
            if not value.startswith(family + "_"):
                continue
            if value == latest:
                return Status.PASS, value, f"{model} 최신 펌웨어"
            mine, newest = _FW_DATE.search(value), _FW_DATE.search(latest)
            if mine and newest and mine.group(1) < newest.group(1):
                return Status.WARN, value, f"{model} 구버전 — 업데이트 필요. 최신: {latest}"
            if mine and newest and mine.group(1) > newest.group(1):
                return (Status.INFO, value,
                        f"{model} 기준표보다 새 버전 — basic.py LATEST_FIRMWARE 갱신 필요")
            return Status.INFO, value, f"{model} 최신({latest})과 문자열이 다름 — 직접 확인"
    shown = props.get("ro.build.display.id") or "-"
    known = " / ".join(f"{m}: {v}" for m, v in LATEST_FIRMWARE.values())
    return Status.WARN, shown, f"기준표에 없는 펌웨어 — 티오더 펌웨어가 아닐 수 있습니다. 기준: {known}"


def norm_sn(text: str) -> str:
    """라벨·바코드 입력과 기기 값을 같은 꼴로 — 공백·하이픈·대소문자 차이는 같은 번호로 본다."""
    return re.sub(r"[\s\-_]", "", str(text or "")).upper()


def check_serial_match(label: str, props: dict[str, str], adb_serial: str) -> TestResult:
    """엔지니어가 입력한 라벨 S/N 과 태블릿 시스템에 기록된 시리얼 비교 (2026-11-24 사용자 요청).
    기판을 바꾸면 케이스 라벨과 시스템 시리얼이 달라진다 — 그걸 잡는 항목."""
    result = TestResult()
    system = props.get("ro.serialno") or props.get("ro.boot.serialno") or adb_serial
    boot = props.get("ro.boot.serialno", "")
    result.add("입력한 라벨 S/N", label.strip() or "-")
    result.add("시스템 시리얼", system or "-")
    if boot and norm_sn(boot) != norm_sn(system):
        # 두 값이 다르면 어느 쪽이 맞는지 엔지니어가 봐야 한다 — 숨기지 않는다
        result.add("부트 시리얼", boot, Status.WARN, "시스템 시리얼과 다름")
    if not label.strip():
        result.add("대조", "라벨 S/N 미입력", Status.WARN, "카드 위 칸에 라벨 S/N 을 찍고 다시 진단")
        result.summary = "라벨 S/N 을 입력하지 않아 대조하지 못했습니다"
    elif norm_sn(label) == norm_sn(system):
        result.add("대조", "일치", Status.PASS)
        result.summary = f"일치 — {system}"
    else:
        result.add("대조", "불일치", Status.FAIL, "기판 교체 후 시리얼 미기록 또는 라벨 오부착")
        result.summary = f"불일치 — 라벨 {label.strip()} / 시스템 {system}"
        result.advice = "기판을 교체한 기기면 시스템 시리얼을 라벨 번호로 다시 써야 합니다. 라벨이 바뀌어 붙었는지도 확인하세요."
    result.status = result.worst()
    return result


class SerialMatchTest(DiagnosticTest):
    """엔지니어용 화면에서만 쓴다 — 기기마다 입력값이 달라 카드가 인스턴스를 만든다(ALL_TESTS 에 없음)."""

    id = "basic.serial_match"
    name = "S/N 일치 (라벨 ↔ 시스템)"
    category = Category.BASIC
    description = "입력한 라벨 S/N 과 태블릿 시스템에 기록된 시리얼이 같은지 확인합니다."

    def __init__(self, label: str = "") -> None:
        self.label = label

    def run(self, adb: Adb, serial: str) -> TestResult:
        return check_serial_match(self.label, adb.getprops(serial), serial)


class DeviceInfoTest(DiagnosticTest):
    id = "basic.info"
    name = "기기 정보"
    category = Category.BASIC
    description = "모델명, 시리얼, 안드로이드 버전, AP(칩셋), 빌드 정보를 수집합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        props = adb.getprops(serial)
        result.raw = "\n".join(f"{k}={v}" for k, v in sorted(props.items()))

        if not props:
            result.status = Status.ERROR
            result.summary = "기기 정보를 읽지 못했습니다."
            return result

        def prop(*keys: str, default: str = "-") -> str:
            for key in keys:
                value = props.get(key)
                if value:
                    return value
            return default

        result.add("제조사", prop("ro.product.manufacturer", "ro.product.vendor.manufacturer"))
        result.add("모델명", prop("ro.product.model", "ro.product.vendor.model"))
        result.add("기기 코드명", prop("ro.product.device", "ro.product.name"))
        serialno = prop("ro.serialno", "ro.boot.serialno", default=serial)
        result.add("시리얼 번호", serialno)

        android = prop("ro.build.version.release")
        sdk = prop("ro.build.version.sdk")
        result.add("안드로이드 버전", f"{android} (API {sdk})")

        result.add("빌드 번호", prop("ro.build.display.id", "ro.build.id"))
        result.add("빌드 날짜", prop("ro.build.date"))
        result.add("보안 패치", prop("ro.build.version.security_patch"))
        fw_status, fw_value, fw_note = check_firmware(props)
        result.add("펌웨어 최신 여부", fw_value, fw_status, fw_note)

        soc = prop(
            "ro.soc.model",
            "ro.board.platform",
            "ro.hardware",
            "ro.chipname",
        )
        soc_maker = prop("ro.soc.manufacturer", default="")
        result.add("AP (칩셋)", f"{soc_maker} {soc}".strip())

        result.add("CPU 아키텍처", prop("ro.product.cpu.abi"))

        # 부트로더 / 하드웨어 리비전 — PCB 리비전 추적에 유용
        result.add("부트로더", prop("ro.bootloader", "ro.boot.bootloader"))
        hw_rev = prop("ro.boot.hardware.revision", "ro.revision", "ro.boot.revision", default="")
        if hw_rev and hw_rev != "-":
            result.add("하드웨어 리비전", hw_rev, Status.INFO, "PCB 리비전 식별에 사용")

        # 부팅 상태 — 정품 펌웨어 여부
        verified = prop("ro.boot.verifiedbootstate", default="")
        if verified:
            st = Status.PASS if verified.lower() == "green" else Status.WARN
            note = "" if verified.lower() == "green" else "부트로더 언락 또는 비정품 펌웨어 가능성"
            result.add("부팅 검증 상태", verified, st, note)

        # 화면 해상도/밀도
        size = adb.shell(serial, "wm size", timeout=10.0).text
        density = adb.shell(serial, "wm density", timeout=10.0).text
        if size:
            result.add("화면 해상도", size.replace("Physical size:", "").strip())
        if density:
            result.add("화면 밀도", density.replace("Physical density:", "").strip() + " dpi")

        # 메모리
        meminfo = adb.read_file(serial, "/proc/meminfo")
        for line in meminfo.splitlines():
            if line.startswith("MemTotal:"):
                kb = to_int(line.split()[1])
                if kb:
                    result.add("RAM 용량", f"{kb / 1024 / 1024:.2f} GB")
                break

        # 가동 시간
        uptime = adb.read_file(serial, "/proc/uptime").split()
        if uptime:
            try:
                seconds = float(uptime[0])
                hours, rem = divmod(int(seconds), 3600)
                result.add("가동 시간", f"{hours}시간 {rem // 60}분")
            except ValueError:
                pass

        result.status = result.worst()
        fw_word = {Status.PASS: "펌웨어 최신", Status.WARN: "펌웨어 확인 필요"}.get(
            fw_status, "펌웨어 기준 확인")
        result.summary = f"{prop('ro.product.model')} / S/N {serialno} / {fw_word}"
        return result


class RootAccessTest(DiagnosticTest):
    id = "basic.access"
    name = "진단 접근 권한"
    category = Category.BASIC
    description = "어떤 깊이까지 진단이 가능한지 확인합니다 (일반 셸 / root)."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        uid = adb.shell(serial, "id", timeout=8.0)
        result.raw = uid.stdout

        is_root = "uid=0" in uid.stdout
        result.add(
            "셸 권한",
            "root" if is_root else "일반 셸 (shell)",
            Status.PASS,
            "root 권한이 있어 전 항목 정밀 진단이 가능합니다"
            if is_root
            else "일반 권한입니다. 대부분 항목은 진단되지만 일부 하드웨어 레지스터는 읽을 수 없습니다",
        )

        # 대표 경로로 실제 접근 가능 범위를 확인한다.
        # 양산(user) 빌드는 SELinux로 sysfs를 막아두는 것이 정상이므로
        # 접근 불가를 '경고'가 아니라 '정보'로 다룬다 — 대신 대체 경로를 함께 안내한다.
        checks = [
            ("배터리 sysfs", "/sys/class/power_supply/battery/uevent", "dumpsys battery 로 대체"),
            ("온도 센서 sysfs", "/sys/class/thermal/thermal_zone0/temp", "dumpsys thermalservice 로 대체"),
            ("입력 장치 목록", "/proc/bus/input/devices", "getevent -pl 로 대체"),
        ]
        blocked = 0
        for label, path, fallback in checks:
            content = adb.read_file(serial, path)
            readable = bool(content.strip())
            if not readable:
                blocked += 1
            result.add(
                label,
                "읽기 가능" if readable else "접근 불가",
                Status.PASS if readable else Status.INFO,
                "" if readable else fallback,
            )

        # getevent 사용 가능 여부 — 터치 진단의 전제
        ge = adb.shell(serial, "getevent -pl 2>&1 | head -5", timeout=12.0)
        can_getevent = "add device" in ge.stdout or "name:" in ge.stdout
        result.add(
            "입력 이벤트 캡처",
            "가능" if can_getevent else "불가",
            Status.PASS if can_getevent else Status.FAIL,
            "" if can_getevent else "터치·버튼 진단을 사용할 수 없습니다",
        )

        result.status = result.worst()
        if is_root:
            result.summary = "root 권한 — 전 항목 정밀 진단 가능"
        elif blocked:
            result.summary = (
                f"일반 권한으로 진단 가능 (sysfs {blocked}개 경로는 차단되어 대체 경로 사용)"
            )
        else:
            result.summary = "일반 권한으로 진단 가능"
        return result
