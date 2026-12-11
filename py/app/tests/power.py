"""전원·배터리·충전 진단.

A/S 진단에서 가장 정보량이 많은 항목이다.
`/sys/class/power_supply/*` 를 우선 읽고, 막히면 `dumpsys battery` 로 폴백한다.
"""

from __future__ import annotations

import re
import time

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult, parse_kv_block, to_int

def parse_loadavg(loadavg: str, cores: int) -> tuple[bool, str]:
    """/proc/loadavg 로 '지금 부하가 걸려 있나'를 판정한다.

    1분 부하가 코어 수의 절반을 넘으면 온도 판정을 신뢰할 수 없다고 본다.
    """
    match = re.match(r"\s*([\d.]+)", loadavg)
    if not match or cores <= 0:
        return False, ""
    load1 = float(match.group(1))
    busy = load1 > cores * 0.5
    return busy, f"부하 {load1:.1f} / {cores}코어" + (" — 사용 중" if busy else " — 유휴")


def parse_cpu_usage(stat1: str, stat2: str) -> float | None:
    """/proc/stat 두 시점의 'cpu' 합계 줄로 실제 CPU 사용률(0~1)을 구한다."""
    def totals(text: str) -> tuple[int, int] | None:
        for line in text.splitlines():
            if line.startswith("cpu "):
                values = [int(v) for v in line.split()[1:]]
                idle = values[3] + (values[4] if len(values) > 4 else 0)  # idle + iowait
                return sum(values), idle
        return None
    a, b = totals(stat1), totals(stat2)
    if not a or not b or b[0] <= a[0]:
        return None
    return 1.0 - (b[1] - a[1]) / (b[0] - a[0])


def _cpu_busy(adb: Adb, serial: str) -> tuple[bool, str]:
    # loadavg 는 커널에서 기다리는(D 상태) 스레드까지 센다 — T2N(TN2511TT16246)은 CPU 가
    # 779% 놀고 있는데도 loadavg 가 늘 5 를 넘어 부하 시험이 매번 '이미 부하 중'으로 건너뛰었다.
    # 그래서 실제 CPU 사용률을 1초 동안 재서 본다. 못 재면 예전 loadavg 판정으로 물러난다.
    stats = adb.shell(serial, "cat /proc/stat; sleep 1; echo ===; cat /proc/stat", timeout=15.0).stdout
    first, _, second = stats.partition("===")
    usage = parse_cpu_usage(first, second)
    if usage is not None:
        busy = usage > 0.5
        return busy, f"CPU 사용률 {usage * 100:.0f}%" + (" — 사용 중" if busy else " — 유휴")
    cores = adb.shell(serial, "cat /proc/cpuinfo", timeout=15.0).stdout.count("processor")
    loadavg = adb.shell(serial, "cat /proc/loadavg", timeout=15.0).stdout
    return parse_loadavg(loadavg, cores)


def parse_thermal_dump(dump: str) -> list[tuple[str, float]]:
    """dumpsys thermalservice 에서 (센서명, ℃) 목록을 뽑는다. 높은 순 정렬.

    주의할 점이 둘 있다.
    - CoolingDevice{...} 는 온도가 아니라 냉각 단계 값이다. 섞이면 100.0 같은
      값이 최고온도로 올라온다.
    - 같은 센서가 HAL 현재값과 캐시값으로 두 번 나온다. 현재값을 써야 한다.
    """
    hal_section = ""
    if "Current temperatures from HAL:" in dump:
        hal_section = dump.split("Current temperatures from HAL:", 1)[1]
        hal_section = hal_section.split("Current cooling devices", 1)[0]
    source = hal_section if "Temperature{" in hal_section else dump

    readings: dict[str, float] = {}
    for match in re.finditer(
        r"Temperature\{mValue=([-\d.]+),\s*mType=(-?\d+),\s*mName=([^,}]+)", source
    ):
        try:
            value = float(match.group(1))
        except ValueError:
            continue
        name = match.group(3).strip()
        if "cooling" in name.lower() or "test" in name.lower():
            continue
        readings[name] = value  # 같은 센서가 여러 번 나오면 마지막(현재)값
    return sorted(readings.items(), key=lambda r: -r[1])


# dumpsys battery 의 health 코드
HEALTH_CODES = {
    1: ("알 수 없음", Status.WARN),
    2: ("양호", Status.PASS),
    3: ("과열", Status.FAIL),
    4: ("수명 종료", Status.FAIL),
    5: ("과전압", Status.FAIL),
    6: ("알 수 없는 고장", Status.FAIL),
    7: ("저온", Status.WARN),
}

# dumpsys battery 의 status 코드. sysfs 는 "Charging" 문자열로, dumpsys 는 숫자로 준다.
# 만충 판정의 핵심 값이라 '2' 로 그대로 찍으면 엔지니어가 못 읽는다.
STATUS_CODES = {
    1: "알 수 없음",
    2: "충전 중",
    3: "방전 중",
    4: "충전 안 함",
    5: "만충",
}

STATUS_TEXT = {
    "Unknown": "알 수 없음",
    "Charging": "충전 중",
    "Discharging": "방전 중",
    "Not charging": "충전 안 함",
    "Full": "만충",
}


def battery_status_text(raw) -> str:
    """충전 상태를 한국어로. 숫자(dumpsys)와 문자열(sysfs) 양쪽을 받는다."""
    if raw is None or str(raw).strip() == "":
        return ""
    code = to_int(raw)
    if code is not None:
        return STATUS_CODES.get(code, f"알 수 없음({code})")
    return STATUS_TEXT.get(str(raw).strip(), str(raw).strip())


HEALTH_TEXT = {
    "Good": ("양호", Status.PASS),
    "Overheat": ("과열", Status.FAIL),
    "Dead": ("수명 종료", Status.FAIL),
    "Over voltage": ("과전압", Status.FAIL),
    "Cold": ("저온", Status.WARN),
    "Unspecified failure": ("알 수 없는 고장", Status.FAIL),
    "Unknown": ("알 수 없음", Status.WARN),
}


def _normalize_voltage(raw: int) -> float:
    """전압 단위를 V로 정규화한다 (uV / mV / V 혼재 대응)."""
    value = float(raw)
    while value > 100:  # 4400000(uV) -> 4400(mV) -> 4.4(V)
        value /= 1000.0
    return value


def _normalize_current(raw: int) -> float:
    """표준 power_supply sysfs의 µA를 mA로 변환한다.

    크기로 단위를 추측하면 50,000µA(50mA)가 50,000mA로 표시된다.
    비표준 벤더 단위는 실기기 근거가 있을 때만 별도 대응한다.
    """
    return raw / 1000.0


# 2026-11-19 사용자 확인: S2N·S2PRON·T2N = 논배터리(전원보드 직결), S2·S2PRO = 배터리 모델.
# 시리얼로 가른다: 끝에 N 이 붙으면 논배터리(S2N·S2PRON), TN 으로 시작하면 T2N(논배터리).
# 모델명(ro.product.model)은 S2PRO 도 'T2N' 으로 찍혀 못 쓴다.
def batteryless_model(props: dict[str, str]) -> str:
    serialno = (props.get("ro.serialno") or props.get("ro.boot.serialno") or "").strip().upper()
    if serialno.startswith("TN"):
        return "T2N"
    if serialno.endswith("N"):
        return "S2N/S2PRON"
    return ""


class BatteryTest(DiagnosticTest):
    id = "power.battery"
    name = "배터리 상태"
    category = Category.RADIO
    description = "배터리 보고값으로 성능 유지율·열화 용량·현재 충전량·사이클을 확인합니다. 실사용 수명은 별도 시험이 필요합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()

        model = batteryless_model(adb.getprops(serial))
        if model:
            # 논배터리 모델은 전원보드 직결이라 배터리 값이 가짜다(T2N 실측: 4165mV · -23.5℃ ·
            # 저온 보호로 '충전 안 함'). 이걸 판정하면 멀쩡한 기기가 전부 불합격이 된다.
            dump = adb.shell(serial, "dumpsys battery", timeout=15.0)
            result.raw = dump.stdout
            result.add("모델", f"{model} — 논배터리(전원보드 직결)", Status.INFO,
                       "S2N·S2PRON·T2N 은 배터리가 없는 모델입니다 (2026-11-19 사용자 확인)")
            result.status = Status.INFO
            result.summary = f"{model} 논배터리 모델 — 배터리 검사 대상 아님"
            return result

        # 1) sysfs 우선 — 훨씬 상세하다
        uevent = adb.read_file(serial, "/sys/class/power_supply/battery/uevent")
        sysfs = parse_kv_block(uevent, sep="=")
        # 접두사 POWER_SUPPLY_ 제거
        sysfs = {k.removeprefix("POWER_SUPPLY_"): v for k, v in sysfs.items()
                 if k.startswith("POWER_SUPPLY_")}

        # 2) dumpsys 폴백/보강
        dump = adb.shell(serial, "dumpsys battery", timeout=15.0)
        dumped = parse_kv_block(dump.stdout, sep=":") if dump.ok else {}
        result.raw = (uevent + "\n\n" + dump.stdout + "\n" + dump.stderr).strip()

        known_dump = {"voltage", "temperature", "health", "status", "level", "present", "Charge counter"}
        if not sysfs and not known_dump.intersection(dumped):
            result.status = Status.ERROR
            result.summary = "배터리 정보를 읽지 못했습니다."
            result.advice = "USB 디버깅 연결 상태를 확인하고 다시 시도해 주세요."
            return result

        # 미장착 보고를 직결 정상/배터리 불량으로 단정하지 않는다.
        present = sysfs.get("PRESENT", dumped.get("present", "")).lower()
        absent = present in ("0", "false")
        if absent:
            result.add("배터리 감지", "기기가 미감지로 보고", Status.WARN,
                       "배터리 장착 여부를 확인하세요. 직결 전원인지 연결 불량인지 이 값만으로 구분할 수 없습니다")
            # 미감지 상태의 전압/health 고정값으로 과방전·수명 종료를 판정하지 않는다.
            # 원본은 보존하되 배터리 자체의 수치 판정은 장착 확인 뒤로 미룬다.
            for label in ("전압", "전류", "온도", "건강 상태", "잔량", "설계 용량",
                          "현재 완충 용량 (기기 보고)", "성능 유지율 (추정)",
                          "열화로 감소한 용량 (추정)", "현재 남은 충전량", "충방전 사이클"):
                result.add(label, "확인 불가", Status.INFO, "배터리 미감지 보고로 수치 판정을 보류합니다")
            result.add("사용 중 소모량", "미측정", Status.INFO)
            result.status = Status.WARN
            result.summary = "배터리 미감지 보고 — 장착 여부 확인 필요 (불량 확정 아님)"
            result.advice = "배터리 장착형이면 연결 상태를 확인하고 재검하세요. 직결 전원 개체는 배터리 성능 검사 대상이 아닙니다."
            return result
        if "UPDATES STOPPED" in dump.stdout.upper():
            result.add("실시간 갱신", "중지됨", Status.WARN,
                       "dumpsys 배터리 값이 고정 또는 모의 값일 수 있어 실측으로 신뢰할 수 없습니다")

        # --- 전압 ---
        volt_raw = to_int(sysfs.get("VOLTAGE_NOW"))
        if volt_raw is None or volt_raw <= 0:
            volt_raw = to_int(dumped.get("voltage"))
        if volt_raw is not None and volt_raw > 0:
            volts = _normalize_voltage(volt_raw)
            if volts < 3.0:
                st, note = Status.FAIL, "과방전 영역 — 배터리 교체 또는 충전 회로 점검 필요"
            elif volts < 3.4:
                st, note = Status.WARN, "잔량이 매우 낮습니다"
            elif volts > 4.5:
                st, note = Status.FAIL, "과전압 — 충전 IC 불량 의심"
            else:
                st, note = Status.PASS, ""
            result.add("전압", f"{volts:.3f} V", st, note)
        else:
            result.add("전압", "확인 불가", Status.INFO,
                       "유효한 양수 전압이 없습니다. 미지원·미감지·측정 오류 가능성이므로 장착 여부와 원본을 확인하세요")

        # --- 전류 ---
        cur_raw = to_int(sysfs.get("CURRENT_NOW"))
        if cur_raw is not None:
            ma = _normalize_current(cur_raw)
            result.add("전류", f"{ma:+.1f} mA", Status.INFO,
                       "sysfs CURRENT_NOW (µA → mA). 순간 배터리 전류이며, 방향은 충전 상태와 대조하세요")
        else:
            result.add("전류", "확인 불가", Status.INFO, "기기가 CURRENT_NOW를 제공하지 않거나 접근이 제한됩니다")

        # --- 온도 ---
        # 서미스터가 없거나 미지원인 기기는 -250(=-25.0℃), -1, 0 같은 고정값을 돌려준다.
        # 이런 값을 실제 온도로 믿으면 '저온' 오진이 난다.
        temp_raw = to_int(sysfs.get("TEMP"))
        if temp_raw is None:
            temp_raw = to_int(dumped.get("temperature"))
        temp_valid = False
        if temp_raw is not None:
            celsius = temp_raw / 10.0
            if celsius <= -20 or celsius >= 150:
                result.add(
                    "온도",
                    "측정 불가",
                    Status.INFO,
                    f"기기가 비정상 값({celsius:.1f}℃)을 보고합니다 — 배터리 서미스터 미탑재/미지원",
                )
            else:
                temp_valid = True
                if celsius >= 50:
                    st, note = Status.FAIL, "과열 — 배터리/충전 IC 점검 필요"
                elif celsius >= 45:
                    st, note = Status.WARN, "온도가 높습니다"
                elif celsius <= 0:
                    st, note = Status.WARN, "저온 상태"
                else:
                    st, note = Status.PASS, ""
                result.add("온도", f"{celsius:.1f} ℃", st, note)

        # --- 건강 상태 ---
        health_raw = sysfs.get("HEALTH") or dumped.get("health")
        if health_raw:
            code = to_int(health_raw)
            if code is not None and code in HEALTH_CODES:
                text, st = HEALTH_CODES[code]
            else:
                text, st = HEALTH_TEXT.get(str(health_raw), (str(health_raw), Status.INFO))
            # 온도를 못 읽는 기기는 health가 항상 '저온'으로 굳어 있는 경우가 많다
            if not temp_valid and text in ("저온", "과열"):
                result.add(
                    "건강 상태",
                    f"{text} (참고용)",
                    Status.WARN,
                    "온도를 측정하지 못해 상태 코드의 진위를 확인할 수 없습니다. 실제 온도·배터리 장착 여부를 확인하세요 (불량 확정 아님)",
                )
            else:
                result.add("건강 상태", text, st,
                           "기기의 상태 코드입니다. '양호'는 용량·사용시간·남은 수명 보증이 아닙니다")

        # --- 잔량 ---
        level = to_int(sysfs.get("CAPACITY"))
        if level is None or not 0 <= level <= 100:
            raw_level = to_int(dumped.get("level"))
            scale = to_int(dumped.get("scale"), 100)
            level = (raw_level / scale * 100
                     if raw_level is not None and scale is not None and scale > 0
                     and 0 <= raw_level <= scale else None)
        if level is not None and not absent:
            result.add("잔량", f"{level:g} %", Status.INFO, "현재 충전 비율이며 성능 유지율이 아닙니다")
        else:
            result.add("잔량", "확인 불가", Status.INFO)

        # --- 용량 기반 성능 추정. 남은 사용 연수나 실부하 성능이 아니다. ---
        full = to_int(sysfs.get("CHARGE_FULL"))
        design = to_int(sysfs.get("CHARGE_FULL_DESIGN"))
        for label, value, source in (
            ("설계 용량", design, "CHARGE_FULL_DESIGN"),
            ("현재 완충 용량 (기기 보고)", full, "CHARGE_FULL"),
        ):
            valid = value is not None and value > 0 and not absent
            result.add(label, f"{value / 1000:.0f} mAh" if valid else "확인 불가", Status.INFO,
                       f"sysfs {source} (µAh → mAh)" if valid else "유효한 기기 보고값이 없습니다 (미지원·접근 제한·미감지 가능)")
        if full is not None and design is not None and full > 0 and design > 0 and not absent:
            ratio = full / design * 100
            # 기존 60% FAIL은 기종별 기준 없이 불량을 단정하므로 없앤다.
            # 80%는 재검 안내용 참고선이며 교체/합불 기준이 아니다.
            st = Status.WARN if ratio < 80 or ratio > 100 else Status.INFO
            note = "현재 완충 용량 / 설계 용량. 게이지 추정치이며 남은 수명이나 실사용시간 비율이 아닙니다"
            if ratio < 80:
                note += ". 참고선 80% 미만 — 동일 조건 방전 시험으로 재확인하세요 (불량 확정 아님)"
            elif ratio > 100:
                note += ". 설계값 초과 — 제조 편차·학습값·설계값을 확인하세요"
            result.add(
                "성능 유지율 (추정)",
                f"{ratio:.1f} %",
                st,
                note,
            )
            result.add("열화로 감소한 용량 (추정)",
                       f"{(design - full) / 1000:.0f} mAh ({100 - ratio:.1f} %)" if full <= design else "산정 보류",
                       Status.INFO, "설계 용량 − 현재 완충 용량. 이번 사용에서 소비한 충전량과 다릅니다")
        else:
            result.add("성능 유지율 (추정)", "확인 불가", Status.WARN,
                       "설계·완충 용량의 유효한 값이 필요합니다. 잔량%나 전압으로 대신 계산하지 않습니다. 불량 판정이 아닙니다")
            result.add("열화로 감소한 용량 (추정)", "확인 불가", Status.INFO,
                       "설계 용량과 현재 완충 용량을 모두 확인해야 합니다")

        # CHARGE_NOW와 Android Charge counter는 잔여 충전량이다.
        # Linux CHARGE_COUNTER는 상대 카운터일 수 있어 여기에 섞지 않는다.
        remaining = to_int(sysfs.get("CHARGE_NOW"))
        remaining_source = "sysfs CHARGE_NOW"
        if remaining is None or remaining < 0:
            remaining = to_int(dumped.get("Charge counter"))
            remaining_source = "Android Charge counter"
        if remaining is not None and remaining >= 0 and not absent:
            inconsistent = full is not None and full > 0 and remaining > full
            note = f"{remaining_source} (µAh → mAh). 열화량·누적 소비량이 아니며 기기 고정값 여부는 실측 대조가 필요합니다"
            if inconsistent:
                note += ". 보고된 완충 용량보다 큽니다 — 보고값 불일치로 재확인 필요"
            result.add("현재 남은 충전량", f"{remaining / 1000:.0f} mAh",
                       Status.WARN if inconsistent else Status.INFO, note)
        else:
            result.add("현재 남은 충전량", "확인 불가", Status.INFO, "유효한 잔여 충전량 보고값이 없습니다")
        result.add("사용 중 소모량", "미측정", Status.INFO,
                   "이번 검사는 한 시점의 조회입니다. 소비량은 충전 없는 측정 구간의 시작·종료 충전량 또는 전류 적산이 필요합니다")

        # --- 충전 사이클 ---
        cycles = to_int(sysfs.get("CYCLE_COUNT"))
        if cycles is not None and cycles >= 0 and not absent:
            result.add("충방전 사이클", f"{cycles} 회", Status.INFO,
                       "sysfs CYCLE_COUNT의 기기 보고값. 케이블 연결 횟수와 다릅니다. 0은 새 배터리 보증이 아니며 기종별 기록 방식을 확인하세요")
        else:
            result.add("충방전 사이클", "확인 불가", Status.WARN,
                       "유효한 CYCLE_COUNT가 없습니다. 미지원·접근 제한 가능성이며 0회로 간주하지 않습니다")

        # --- 충전기 연결 ---
        ac = adb.read_file(serial, "/sys/class/power_supply/ac/online").strip()
        usb = adb.read_file(serial, "/sys/class/power_supply/usb/online").strip()
        plugged = dumped.get("AC powered") == "true" or dumped.get("USB powered") == "true"
        if ac or usb:
            connected = ac == "1" or usb == "1"
        else:
            connected = plugged
        source = "AC 어댑터" if ac == "1" else ("USB" if usb == "1" or plugged else "없음")
        result.add(
            "충전기 인식",
            f"{'연결됨' if connected else '미연결'} ({source})",
            Status.PASS if connected else Status.INFO,
            "" if connected else "USB 케이블로 연결되어 있는데 미연결로 보이면 충전 회로/커넥터 점검이 필요합니다",
        )

        # --- 충전 상태 ---
        status_raw = sysfs.get("STATUS") or dumped.get("status")
        status_text = battery_status_text(status_raw)
        if status_text:
            # 잔량 100% 인데 충전이 끝나지 않았으면 그 100% 는 만충이 아니다.
            # 게이지가 계산한 잔량과 충전 IC 가 보고하는 종료 여부가 어긋난 것이라
            # 정상기 기준값 없이도 판정할 수 있다(자기모순 검사).
            # TO2401GB13246(S2PRO) 실측: level=100 / status=2(충전 중) / 4.13V —
            # 100% 표시 후에도 전압이 계속 올랐다. 배터리 교체 판정의 근거가 됐다.
            if level == 100 and connected and status_text != "만충":
                result.add(
                    "충전 상태",
                    f"{status_text} (잔량 100%)",
                    Status.WARN,
                    "잔량이 100% 인데 충전 종료가 보고되지 않았습니다 — 표시된 100% 는 "
                    "만충이 아닐 수 있습니다. 잔량계 오차 또는 충전 종료 회로를 확인하세요",
                )
            else:
                result.add("충전 상태", status_text, Status.INFO)

        # --- 기술/제조사 ---
        tech = sysfs.get("TECHNOLOGY") or dumped.get("technology")
        if tech:
            result.add("배터리 종류", tech, Status.INFO)

        result.status = result.worst()
        fails = [f for f in result.findings if f.status is Status.FAIL]
        if fails:
            result.summary = "배터리/충전 회로 이상: " + ", ".join(f.label for f in fails)
            result.advice = (
                "배터리 커넥터 접촉, 충전 IC(PMIC) 주변 납땜, USB 커넥터 단자를 점검하세요.\n"
                "과전압/과열이 함께 나타나면 충전 IC 교체를 우선 검토합니다."
            )
        elif result.status is Status.WARN:
            result.summary = "배터리 보고값 확인: 경고 또는 확인 불가 항목이 있습니다 (불량 확정 아님)"
        else:
            result.summary = "조회한 배터리 보고값에 경고 없음 — 실사용 성능·충전 회로 전체 정상 보증 아님"
        if not fails:
            result.advice = (
                "성능 유지율은 기기의 용량 추정값입니다. 실제 사용시간·전압 급락·갑작스러운 꺼짐은 "
                "배터리 장착을 확인한 뒤 동일 부하·밝기·온도 조건의 방전 시험으로 확인하세요. "
                "남은 사용 연수와 평생 누적 소비량은 이 검사로 산정하지 않습니다."
            )
        return result


class ChargingPortTest(DiagnosticTest):
    id = "power.usb"
    name = "USB 커넥터·충전 포트"
    category = Category.RADIO
    description = "USB 연결 형태, 데이터 통신, 충전 전류 협상 상태를 확인합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw_parts: list[str] = []

        # USB 상태
        usb_uevent = adb.read_file(serial, "/sys/class/power_supply/usb/uevent")
        raw_parts.append(usb_uevent)
        usb = {
            k.replace("POWER_SUPPLY_", ""): v
            for k, v in parse_kv_block(usb_uevent, sep="=").items()
        }

        # 데이터 통신은 지금 이 연결 자체가 증거다
        result.add(
            "USB 데이터 통신",
            "정상 (ADB 연결됨)",
            Status.PASS,
            "PC와 데이터 통신이 되고 있으므로 D+/D- 라인은 정상입니다",
        )

        usb_type = usb.get("REAL_TYPE") or usb.get("TYPE") or usb.get("USB_TYPE")
        if usb_type:
            result.add("충전기 타입", usb_type, Status.INFO)

        volt = to_int(usb.get("VOLTAGE_NOW"))
        if volt:
            volts = _normalize_voltage(volt)
            if volts < 4.0:
                st, note = Status.WARN, "입력 전압이 낮습니다 — 케이블/어댑터/커넥터 점검"
            else:
                st, note = Status.PASS, ""
            result.add("USB 입력 전압", f"{volts:.2f} V", st, note)

        cur_max = to_int(usb.get("CURRENT_MAX"))
        if cur_max:
            ma = _normalize_current(cur_max)
            result.add("협상 전류", f"{ma:.0f} mA", Status.INFO)

        # USB 기능 구성
        state = adb.read_file(serial, "/sys/class/android_usb/android0/state").strip()
        if state:
            raw_parts.append(f"android_usb state: {state}")
            result.add("USB 상태", state, Status.PASS if state == "CONFIGURED" else Status.INFO)

        # OTG 지원
        otg = adb.shell(serial, "pm list features | grep -i usb", timeout=12.0)
        raw_parts.append(otg.stdout)
        if "usb.host" in otg.stdout:
            result.add("USB OTG(호스트)", "지원", Status.PASS)
        if "usb.accessory" in otg.stdout:
            result.add("USB 액세서리", "지원", Status.INFO)

        result.raw = "\n\n".join(p for p in raw_parts if p).strip()
        result.status = result.worst()
        result.summary = (
            "USB 포트 확인 필요" if result.has_problem else "USB 포트 정상"
        )
        return result


# 식힘 재측정 (2026-11-24): 55℃(주의선) 이상이면 15초마다 다시 재며 최대 3분 기다린다.
# 3분은 실측 근거 없는 대기 시간이다 — 판정선(55/70℃)은 그대로. 부팅 직후 식는 곡선을 재면 다시 정한다.
COOL_RECHECK_C = 55.0
COOL_WAIT_S = 180
COOL_EVERY_S = 15


class ThermalTest(DiagnosticTest):
    id = "power.thermal"
    name = "온도 센서 (발열)"
    category = Category.RADIO
    description = "AP·배터리·PMIC 등 온도 센서를 읽어 이상 발열을 확인합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        readings, result.raw, denied = self._read(adb, serial)
        if denied:
            result.status = Status.SKIP
            result.summary = "온도 센서 정보에 접근할 수 없습니다 (권한 제한)."
            result.advice = (
                "일반 셸에서 /sys/class/thermal 접근이 차단된 기기입니다.\n"
                "다른 항목의 결과로 발열 여부를 판단하세요."
            )
            return result
        if not readings:
            result.status = Status.SKIP
            result.summary = "온도 센서 정보를 읽지 못했습니다."
            return result

        # 온도만 보고 판정하면 안 된다. 공장 DRAM 테스트나 에이징을 돌려놓은 채로
        # 진단하면 정상 기판도 70℃ 를 넘긴다(실측: DRAM 테스트 구동 중 77.3℃).
        # 부하가 걸려 있으면 불량으로 단정하지 않고 무부하 재검을 요구한다.
        busy, load_note = _cpu_busy(adb, serial)
        first = max(readings, key=lambda r: r[1])

        # 부팅 직후엔 정상 기판도 뜨거워 불합격이 났다 (2026-11-24 사용자: "부팅할 때 뜨거워져서 불합격").
        # 55℃ 이상이면 바로 판정하지 않고 식기를 기다리며 다시 잰다 — 계속 높을 때만 그 값으로 판정.
        began, rechecks = time.monotonic(), 0
        while max(r[1] for r in readings) >= COOL_RECHECK_C and time.monotonic() - began < COOL_WAIT_S:
            time.sleep(COOL_EVERY_S)
            again, raw, _ = self._read(adb, serial)
            if not again:  # 기기가 빠졌거나 못 읽음 — 마지막으로 읽은 값으로 판정
                break
            readings, rechecks = again, rechecks + 1
            result.raw += "\n\n--- 재측정 ---\n" + raw
            busy, load_note = _cpu_busy(adb, serial)
        waited = int(time.monotonic() - began)
        if rechecks:
            uptime = to_int(adb.read_file(serial, "/proc/uptime").split(".")[0].strip() or None)
            booted = f" · 켜진 지 {uptime // 60}분" if uptime is not None else ""
            last = max(readings, key=lambda r: r[1])
            result.add("식힘 재측정", f"처음 {first[1]:.1f}℃ → {waited}초 뒤 {last[1]:.1f}℃{booted}",
                       Status.INFO, "처음 값이 높아 식기를 기다려 다시 잰 값으로 판정")

        hottest = max(readings, key=lambda r: r[1])
        # 부하 중인데도 55℃ 미만이면 오히려 정상의 증거다 — 보류는 '부하 + 고온'일 때만.
        # (2026-11-19 T2N TN2511TT16246: 부하 5.3/8 · 35.6℃ 가 '주의'로 떠 불합격이 됐었다)
        hold = busy and hottest[1] >= 55
        if load_note:
            result.add("측정 시점 CPU 부하", load_note,
                       Status.WARN if hold else Status.INFO,
                       "부하 중 고온이라 온도 판정이 성립하지 않습니다" if hold else "")
        return self._judge(result, readings, busy, hottest)

    @staticmethod
    def _read(adb: Adb, serial: str) -> tuple[list[tuple[str, float]], str, bool]:
        """(온도 목록, 원본, 권한으로 막힘). 재측정에서도 같은 경로로 읽으려고 뺐다."""
        zones = adb.shell(
            serial,
            "for z in /sys/class/thermal/thermal_zone*; do "
            'echo "$(cat $z/type 2>/dev/null)=$(cat $z/temp 2>/dev/null)"; done',
            timeout=20.0,
        )
        raw = zones.stdout

        readings: list[tuple[str, float]] = []
        for line in zones.stdout.splitlines():
            name, _, value = line.strip().partition("=")
            temp = to_int(value)
            if not name or temp is None:
                continue
            celsius = temp / 1000.0 if abs(temp) > 1000 else float(temp)
            if celsius <= -50 or celsius > 200:  # 비정상 스케일은 버린다
                continue
            if "cooling" in name.lower() or "test" in name.lower():
                continue  # 냉각 장치는 온도가 아니다
            readings.append((name, celsius))

        if not readings:
            # thermal_zone 접근이 막힌 기기 → dumpsys thermalservice 폴백
            dump = adb.shell(serial, "dumpsys thermalservice", timeout=20.0)
            raw += "\n\n" + dump.stdout
            if "Temperature{" not in dump.stdout:
                return [], raw, True
            readings = parse_thermal_dump(dump.stdout)
        return readings, raw, False

    @staticmethod
    def _judge(result: TestResult, readings: list[tuple[str, float]], busy: bool,
               hottest: tuple[str, float]) -> TestResult:
        for name, celsius in sorted(readings, key=lambda r: -r[1])[:12]:
            if celsius >= 70:
                st, note = (Status.WARN, "부하 중 고온 — 무부하로 재검 필요") if busy \
                    else (Status.FAIL, "이상 발열")
            elif celsius >= 55:
                st, note = Status.WARN, "온도가 높습니다"
            else:
                st, note = Status.PASS, ""
            result.add(name, f"{celsius:.1f} ℃", st, note)

        result.status = result.worst()
        if busy and hottest[1] >= 55:
            result.summary = (
                f"부하 중 측정 — 최고 {hottest[0]} {hottest[1]:.1f}℃ (판정 보류)"
            )
            result.advice = (
                "CPU 부하가 걸린 상태라 발열 판정을 내릴 수 없습니다.\n"
                "공장 테스트·에이징을 종료하고 몇 분 식힌 뒤 이 항목만 다시 검사하세요."
            )
        elif result.status is Status.FAIL:
            result.summary = f"이상 발열 감지 — 최고 {hottest[0]} {hottest[1]:.1f}℃"
            result.advice = (
                "전원부 쇼트, PMIC 불량, AP 방열 패드 미부착 여부를 점검하세요.\n"
                "무부하 상태에서도 70℃ 이상이면 기판 전원부 이상 가능성이 높습니다."
            )
        elif result.status is Status.WARN:
            # 예전엔 55~70℃ 주의(=불합격)인데도 '온도 정상'이라 찍혀 판정과 문구가 엇갈렸다
            result.summary = f"온도 높음 — 최고 {hottest[0]} {hottest[1]:.1f}℃ (식힌 뒤에도 55℃ 이상)"
        else:
            result.summary = f"온도 정상 — 최고 {hottest[0]} {hottest[1]:.1f}℃"
        return result


# ---------------------------------------------------------------- 부하 발열 시험
#
# 기준은 정상기 1대뿐이다(TO2209FB200637N, S2): 유휴 42℃ → 8코어 부하 2분에 75℃ 평탄,
# 스로틀링 없음. S2 Pro(T610) 곡선은 아직 없다. 그래서 온도·클럭으로는 FAIL 을 내지
# 않고 WARN 까지만 준다(절대 규칙 5). FAIL 은 부하 중 꺼짐·재부팅 하나뿐이다 —
# '전원이 안 켜져요'를 그 자리에서 재현한 것이라 기준값이 필요 없다.
LOAD_SECONDS = 120
LOAD_SAMPLE_EVERY = 15
HOT_WARN_C = 90.0          # 0637 정상 사례 75℃ 평탄에 여유를 둔 참고선
FREQ_DROP_WARN = 0.7       # 부하 끝 무렵 클럭이 최대의 70% 밑이면 스로틀링으로 본다
THERMAL_STATUS_WARN = 3    # Android Thermal Status: 3 = SEVERE


def start_cpu_load(adb: Adb, serial: str, seconds: int) -> None:
    """전 코어에 busy loop 를 건다. timeout 으로 스스로 끝나므로 뒷정리가 필요 없다."""
    cores = max(1, adb.shell(serial, "cat /proc/cpuinfo", timeout=15.0).stdout.count("processor"))
    adb.shell(
        serial,
        f"for i in $(seq {cores}); do nohup timeout {seconds} sh -c "
        "'while :; do :; done' >/dev/null 2>&1 </dev/null & done",
        timeout=25.0,
    )


def parse_thermal_status(dump: str) -> int | None:
    """dumpsys thermalservice 의 'Thermal Status: N' (0=없음 … 6=차단)."""
    match = re.search(r"Thermal Status:\s*(\d)", dump)
    return int(match.group(1)) if match else None


def parse_freq_ratio(cur: str, peak: str) -> float | None:
    """policy 별 현재/최대 클럭 비율 중 가장 큰 값. 못 읽으면 None.

    big.LITTLE 이라 작은 클러스터가 늘 낮게 나온다. 최소값을 쓰면 정상기도 스로틀링으로
    나오므로 '가장 잘 버티는 클러스터'를 본다 — 이것마저 떨어지면 전체가 깎인 것이다.
    """
    cur_values = [to_int(v) for v in cur.split()]
    max_values = [to_int(v) for v in peak.split()]
    ratios = [
        c / m for c, m in zip(cur_values, max_values) if c and m and m > 0
    ]
    return max(ratios) if ratios else None


def judge_thermal_load(
    peak: float | None,
    status_max: int | None,
    freq_ratio: float | None,
    survived: bool,
) -> tuple[Status, str]:
    """부하 시험 판정. 근거 없는 FAIL 을 내지 않는다(위 기준값 주석 참조)."""
    if not survived:
        return Status.FAIL, "부하 중 꺼짐/재부팅 — 전원부(PMIC·배터리·레귤레이터) 불량 재현"
    notes = []
    if peak is not None and peak >= HOT_WARN_C:
        notes.append(f"최고 {peak:.1f}℃ — 정상 사례(75℃ 평탄)보다 높음, 방열 패드·전원부 점검")
    if status_max is not None and status_max >= THERMAL_STATUS_WARN:
        notes.append(f"시스템 발열 단계 {status_max} (SEVERE 이상)")
    if freq_ratio is not None and freq_ratio < FREQ_DROP_WARN:
        notes.append(f"클럭이 최대의 {freq_ratio * 100:.0f}% 로 떨어짐 — 스로틀링")
    if notes:
        return Status.WARN, " / ".join(notes)
    return Status.PASS, ""


class ThermalLoadTest(DiagnosticTest):
    id = "power.thermal_load"
    name = "발열·스로틀링 (부하 시험)"
    category = Category.RADIO
    description = (
        f"전 코어에 {LOAD_SECONDS}초 부하를 걸어 온도 상승 곡선, 스로틀링, 부하 중 "
        "꺼짐·재부팅, 배터리 전압 강하를 봅니다. 약한 전원부는 부하에서 드러납니다."
    )
    timeout = LOAD_SECONDS + 150.0

    def _uptime(self, adb: Adb, serial: str) -> float | None:
        match = re.match(r"\s*([\d.]+)", adb.shell(serial, "cat /proc/uptime", timeout=10.0).stdout)
        return float(match.group(1)) if match else None

    def _voltage(self, adb: Adb, serial: str) -> int | None:
        mv = to_int(parse_kv_block(adb.shell(serial, "dumpsys battery", timeout=15.0).stdout, sep=":").get("voltage"))
        # 직결 개체는 0 을 낸다(power.py 상단 참조). 실제 값처럼 보이지 않게 버린다.
        return mv if mv and 2000 <= mv <= 5000 else None

    def run(self, adb: Adb, serial: str) -> TestResult:
        import time

        result = TestResult()
        raw: list[str] = []

        # 이미 부하가 걸려 있으면 곡선이 성립하지 않는다 (DRAM 테스트 77℃ 오진과 같은 이유)
        busy, load_note = _cpu_busy(adb, serial)
        if busy:
            result.status = Status.SKIP
            result.summary = f"이미 부하 중이라 시험을 건너뜀 ({load_note})"
            result.advice = "공장 테스트·에이징을 끄고 몇 분 식힌 뒤 이 항목만 다시 검사하세요."
            return result

        idle_dump = adb.shell(serial, "dumpsys thermalservice", timeout=20.0).stdout
        idle = parse_thermal_dump(idle_dump)
        if not idle:
            result.status = Status.SKIP
            result.summary = "온도 센서를 읽지 못해 부하 시험을 할 수 없습니다."
            result.raw = idle_dump
            return result

        freq_max = adb.shell(
            serial, "cat /sys/devices/system/cpu/cpufreq/policy*/cpuinfo_max_freq 2>/dev/null",
            timeout=10.0,
        ).stdout
        idle_mv = self._voltage(adb, serial)
        up_before = self._uptime(adb, serial)

        start_cpu_load(adb, serial, LOAD_SECONDS)
        began = time.monotonic()

        curve: list[tuple[int, float]] = []
        status_max: int | None = parse_thermal_status(idle_dump)
        freq_ratio: float | None = None
        load_mv: int | None = None
        while time.monotonic() - began < LOAD_SECONDS:
            time.sleep(LOAD_SAMPLE_EVERY)
            dump = adb.shell(serial, "dumpsys thermalservice", timeout=20.0)
            if not dump.ok:
                break  # 연결이 끊겼다 — 아래에서 재부팅인지 가린다
            temps = parse_thermal_dump(dump.stdout)
            if temps:
                curve.append((int(time.monotonic() - began), temps[0][1]))
            st = parse_thermal_status(dump.stdout)
            if st is not None:
                status_max = max(status_max or 0, st)
            # 클럭과 전압은 부하가 충분히 오른 뒤(후반부) 값을 쓴다
            if time.monotonic() - began >= LOAD_SECONDS / 2:
                cur = adb.shell(
                    serial,
                    "cat /sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq 2>/dev/null",
                    timeout=10.0,
                ).stdout
                ratio = parse_freq_ratio(cur, freq_max)
                if ratio is not None:
                    freq_ratio = ratio if freq_ratio is None else min(freq_ratio, ratio)
                load_mv = self._voltage(adb, serial) or load_mv

        # 연결이 끊겼으면 돌아오기를 기다린 뒤 가동시간으로 재부팅인지 가린다.
        # USB 만 잠깐 빠진 것을 재부팅으로 찍으면 안 된다(watch.py is_reboot 와 같은 논리).
        up_after = self._uptime(adb, serial)
        waited = 0
        while up_after is None and waited < 120:
            time.sleep(5)
            waited += 5
            up_after = self._uptime(adb, serial)
        survived = up_after is not None and (up_before is None or up_after >= up_before)

        peak = max((t for _, t in curve), default=None)
        verdict, note = judge_thermal_load(peak, status_max, freq_ratio, survived)

        result.add("유휴 온도", f"{idle[0][0]} {idle[0][1]:.1f} ℃", Status.INFO)
        if curve:
            result.add(
                f"부하 {LOAD_SECONDS}초 온도 곡선",
                " → ".join(f"{t:.0f}" for _, t in curve) + " ℃",
                Status.INFO,
                f"{LOAD_SAMPLE_EVERY}초 간격. 정상 사례(S2 TO2209FB200637N): 유휴 42℃ → "
                "부하 2분 75℃ 평탄, 스로틀링 없음. S2 Pro 기준 곡선은 아직 없습니다",
            )
        result.add(
            "부하 중 전원 유지",
            "유지됨" if survived else ("꺼짐 — 돌아오지 않음" if up_after is None else "재부팅됨"),
            Status.PASS if survived else Status.FAIL,
            "" if survived else "부하에서 전원이 버티지 못했습니다 — 매장 '전원이 안 켜져요' 재입고 전형",
        )
        result.add(
            "스로틀링 (클럭)",
            f"최대의 {freq_ratio * 100:.0f}%" if freq_ratio is not None else "확인 불가",
            Status.WARN if freq_ratio is not None and freq_ratio < FREQ_DROP_WARN else Status.INFO,
            "" if freq_ratio is not None else "cpufreq 를 읽을 수 없는 빌드입니다 — 발열 단계로만 판단합니다",
        )
        result.add(
            "시스템 발열 단계 (최대)",
            str(status_max) if status_max is not None else "확인 불가",
            Status.WARN if status_max is not None and status_max >= THERMAL_STATUS_WARN else Status.INFO,
            "0=없음 1=경미 2=보통 3=심각 4=위험 5=긴급 6=차단",
        )
        if idle_mv and load_mv:
            # 판정 없이 기록만 한다. 전류를 못 읽는 기종이라 mΩ 로 못 바꾼다.
            # 참고: 열화 셀 TO2401GB13246 은 USB 연결 상태 부하에서 62mV 강하.
            result.add(
                "배터리 전압 (유휴 → 부하)",
                f"{idle_mv} → {load_mv} mV (Δ{idle_mv - load_mv:+d})",
                Status.INFO,
                "강하가 크면 내부저항 상승(열화 셀) 의심. 열화 확정 사례 TO2401GB13246: 62mV",
            )

        if curve:
            raw.append("경과초,최고온도\n" + "\n".join(f"{s},{t}" for s, t in curve))
        raw.append(f"uptime before={up_before} after={up_after}\nfreq max:\n{freq_max}")
        result.raw = "\n\n".join(raw)

        # 곡선 같은 INFO 는 판정에 안 섞는다
        result.status = verdict if verdict is not Status.PASS else result.worst()
        if verdict is Status.FAIL:
            result.summary = "부하 중 전원 꺼짐/재부팅 — 전원부 불량"
            result.advice = (
                "부하에서 꺼지는 기판은 매장에서 그대로 재입고됩니다. 배터리 장착 개체면 "
                "배터리 상태(내부저항) 항목부터, 직결 개체면 파워보드·PMIC 출력을 실측하세요."
            )
        elif verdict is Status.WARN:
            result.summary = f"부하 발열 주의 — {note}"
            result.advice = "AP 방열 패드 부착, 전원부 발열 부품, 쿨링 경로를 점검하세요."
        else:
            result.summary = (
                f"부하 {LOAD_SECONDS}초 버팀 — 최고 {peak:.1f}℃, 스로틀링 없음"
                if peak is not None
                else f"부하 {LOAD_SECONDS}초 버팀 (온도 곡선 수집 실패)"
            )
        return result
