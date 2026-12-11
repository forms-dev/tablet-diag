"""저장소·메모리·커널 로그 진단.

커널 로그 분석은 PCB 결함(I2C 통신 실패, 전원 IC 이상, 부품 probe 실패)의
가장 직접적인 소프트웨어 증거를 제공한다.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime

from ..adb import Adb
from .base import Category, DiagnosticTest, Status, TestResult, to_int

# 하드웨어 결함과 직결되는 커널/HAL 오류 패턴
HW_ERROR_PATTERNS: list[tuple[str, str, str]] = [
    # (정규식, 분류, 점검 가이드)
    (r"i2c[- _]?\d*.*(timeout|nack|transfer (?:error|failed)|arbitration lost)",
     "I2C 통신 실패",
     "해당 버스에 물린 IC의 SDA/SCL 풀업 저항, 납땜, IC 전원을 점검하세요."),
    (r"(mmc|mmcblk)\d*.*(error|timeout|failed|I/O error)",
     "eMMC/저장소 오류",
     "eMMC 납땜 불량 또는 수명 소진 가능성. 저장소 상태를 함께 확인하세요."),
    (r"(regulator|pmic|ldo|buck).*(fail|error|not found|disable)",
     "전원(PMIC/레귤레이터) 이상",
     "전원 IC 출력 전압을 실측하고 부하 쇼트 여부를 확인하세요."),
    (r"(over.?current|ocp|uvlo|over.?voltage|short.?circuit)",
     "과전류/과전압 보호 동작",
     "해당 전원 레일에 쇼트가 있는지 확인하세요. PCB 진단에서 가장 중요한 신호입니다."),
    (r"(touch|ts|tsp|goodix|focaltech|synaptics|himax|novatek).*(fail|error|timeout|not found)",
     "터치 IC 이상",
     "터치 FPC 커넥터와 터치 IC 전원/I2C를 점검하세요."),
    (r"(csi|mipi|camera|cam_).*(error|fail|timeout)",
     "카메라 인터페이스 오류",
     "MIPI CSI 라인과 카메라 모듈 커넥터를 점검하세요."),
    (r"probe (?:of \S+ )?failed|failed to probe|-ENODEV|-ETIMEDOUT",
     "부품 인식(probe) 실패",
     "해당 부품의 실장/납땜 상태와 전원 공급을 점검하세요."),
    # 'bt' 를 그냥 두면 subtitle·obtain 같은 단어까지 걸린다. 단어 경계 필수.
    (r"(wlan|wifi|bluetooth|\bbt\b).*(fail|error|firmware.*(?:load|download).*fail)",
     "무선 모듈 오류",
     "WiFi/BT 모듈 전원, 클럭(32.768kHz), 인터페이스 라인을 점검하세요."),
    (r"(panel|dsi|lcd|display).*(fail|error|timeout)",
     "디스플레이 인터페이스 오류",
     "LCD FPC 커넥터와 MIPI DSI 라인, 패널 전원을 점검하세요."),
    (r"thermal.*(shutdown|critical)",
     "온도 임계 초과",
     "발열원을 찾아 전원부 쇼트 여부를 확인하세요."),
]

# 오탐이 잦아 제외할 패턴
NOISE_PATTERNS = re.compile(
    r"(selinux|avc:|audit|denied|Sched|binder|dropbox|StrictMode)",
    re.IGNORECASE,
)

# 기기가 스스로 죽어서 재시작한 부팅 사유. 사용자가 끄거나 재부팅한 것과 구분한다.
# 'shutdown' 과 'oem' 은 일부러 뺐다 — 정상 전원 종료와 벤더 관례까지 싸잡아
# 잡아서 멀쩡한 기기를 불량으로 만든다. 열 차단은 'thermal' 로 따로 걸린다.
ABNORMAL_BOOT = (
    "panic", "watchdog", "wdog", "wdt", "hw_reset", "hard_reset",
    "thermal", "undervoltage", "rescueparty", "assert", "hang",
)


def extract_last_kmsg(dumpsys_output: str) -> str:
    """dumpsys dropbox --print SYSTEM_LAST_KMSG 출력에서 커널 로그 본문만 잘라낸다.

    앞에 'Drop box contents: N entries' 헤더와 'Searching for: ...' 줄이 붙는데
    그대로 패턴 매칭에 넣으면 엉뚱한 줄이 걸린다. 엔트리 구분선 이후만 쓴다.
    엔트리가 하나도 없으면 구분선도 없으므로 빈 문자열이 된다.
    """
    marker = "=" * 40
    if marker not in dumpsys_output:
        return ""
    return dumpsys_output.split(marker, 1)[1].strip()


# 보호회로 동작·probe 실패·전원 이상은 기판 결함 확정에 가장 가까운 신호라 FAIL 로 올린다.
CRITICAL_HW_ERRORS = {
    "과전류/과전압 보호 동작", "부품 인식(probe) 실패", "전원(PMIC/레귤레이터) 이상",
}


def scan_hw_errors(kernel_text: str) -> tuple[dict[str, list[str]], dict[str, str]]:
    """커널 출력에서 PCB 결함 패턴을 찾아 (분류별 예시줄, 분류별 점검안내) 로 돌려준다.

    **커널 출력만 넣는다.** logcat 을 넣으면 벤더 HAL 의 정상 capability 협상 로그가
    '무선 모듈 오류' 로 걸려 멀쩡한 기기를 불량으로 만든다(오진 이력 1번).
    """
    hits: dict[str, list[str]] = {}
    advice_for: dict[str, str] = {}
    for line in kernel_text.splitlines():
        if NOISE_PATTERNS.search(line):
            continue
        for pattern, kind, advice in HW_ERROR_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                hits.setdefault(kind, [])
                if len(hits[kind]) < 5 and line.strip() not in hits[kind]:
                    hits[kind].append(line.strip())
                advice_for[kind] = advice
                break
    return hits, advice_for


# dropbox 목록에서 기판 예후와 관계있는 태그. (표시 이름, 상태, 안내)
# 전부 '기기가 스스로 죽거나 멈춘 기록'이라 정상기에서는 원래 0 이어야 한다.
# 그래도 정상기 실측 분포가 없어 FAIL 은 안 준다(절대 규칙 5) — 패닉 본문 판정이 FAIL 을 맡는다.
DROPBOX_TAGS: dict[str, tuple[str, Status, str]] = {
    "SYSTEM_LAST_KMSG": ("직전 부팅 커널 로그", Status.INFO, "부팅마다 하나씩 쌓입니다 (이상 아님)"),
    "system_server_watchdog": (
        "시스템 멈춤 (워치독)", Status.WARN,
        "시스템이 응답 없이 멈췄던 기록입니다. 반복되면 eMMC 지연·메모리 이상을 의심하세요",
    ),
    "SYSTEM_RESTART": ("시스템 재시작", Status.WARN, "안드로이드 프레임워크가 죽고 다시 뜬 기록입니다"),
    "SYSTEM_TOMBSTONE": ("네이티브 크래시", Status.INFO, "대부분 소프트웨어 문제입니다"),
    "system_server_crash": ("시스템 서버 크래시", Status.WARN, ""),
    "SYSTEM_FSCK": ("파일시스템 검사", Status.INFO, "비정상 종료 뒤에 남습니다"),
    # 리커버리 모드로 들어갔던 기록 (2026-11-24 사용자 요청). 초기화도 리커버리를 거쳐 INFO 로 둔다.
    "SYSTEM_RECOVERY_LOG": ("리커버리 모드 기록", Status.INFO, "리커버리로 들어갔던 기록 — 초기화 때도 남습니다"),
    "SYSTEM_RECOVERY_KMSG": ("리커버리 커널 로그", Status.INFO, "리커버리 진입 때의 커널 로그"),
}

_DROPBOX_ROW = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (\S+)", re.MULTILINE)


def parse_dropbox_list(dump: str) -> dict[str, list[str]]:
    """`dumpsys dropbox` 목록을 {태그: [시각, ...]} 로. 본문 미리보기 줄은 건너뛴다."""
    tags: dict[str, list[str]] = {}
    for stamp, tag in _DROPBOX_ROW.findall(dump):
        tags.setdefault(tag, []).append(stamp)
    return tags


# 패닉 본문 판정. 'watchdog' 은 기존부터 쓰던 것이고 Oops·lockup 을 더했다.
PANIC_PATTERN = re.compile(
    r"kernel panic|Unable to handle|watchdog|Internal error: Oops|hard ?lockup|soft lockup",
    re.IGNORECASE,
)


def is_abnormal_boot(reason: str) -> bool:
    return any(key in reason.lower() for key in ABNORMAL_BOOT)


def boot_event_counts(history: list[tuple[str, int | None]]) -> dict[str, int]:
    """부팅 이력에서 리커버리 진입 · 정상 종료 없이 꺼짐 · 배터리 부족 종료 횟수 (2026-11-24 사용자 요청).
    사유 문자열은 AOSP bootstat 관례 기준이다 — Unisoc 실기기 값과 아직 대조 안 함.
    rescueparty(크래시 반복으로 시스템이 스스로 리커버리 진입)는 is_abnormal_boot 가 이미 불량으로 잡는다."""
    counts = {"recovery": 0, "power_loss": 0, "battery": 0}
    for reason, _ in history:
        r = reason.lower()
        if is_abnormal_boot(r):
            continue  # 패닉·워치독 등은 '비정상 재부팅'에서 따로 센다
        if "recovery" in r:
            counts["recovery"] += 1
        elif re.search(r"\bcold\b|power_?loss|\bpon\b", r):
            counts["power_loss"] += 1
        elif "battery" in r:
            counts["battery"] += 1
    return counts


def parse_boot_history(raw: str) -> list[tuple[str, int | None]]:
    """persist.sys.boot.reason.history 를 [(사유, epoch초)] 로 파싱한다.

        reboot,8
        reboot,factory_reset,1776327552
        shutdown,thermal,1776320000

    마지막 필드가 숫자면 시각이고 나머지가 사유다. RTC 가 아직 안 잡힌 부팅은
    시각이 8 처럼 말이 안 되는 값으로 남으므로 값 자체를 신뢰하지 않는다.
    """
    entries: list[tuple[str, int | None]] = []
    for line in raw.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        if len(parts) > 1 and parts[-1].isdigit():
            entries.append((",".join(parts[:-1]), int(parts[-1])))
        else:
            entries.append((line, None))
    return entries


# 순차 쓰기 속도 판정 기준 (MB/s).
#
# ITAB X40L Plus(S2) 실측:
#   TO2209FB212772N  46.2  정상기 (기준값)
#   TO2209FB200637N  39.5  초기화 2~3배 지연 개체인데 저장소는 전 경로 정상.
#                          3GB 연속 쓰기 평탄, 읽기 153 MB/s, 3GB 삭제+sync 1.5s.
#                          초기화 지연을 곧바로 eMMC 불량으로 읽으면 안 된다.
#   TO2209FB204833    7.3  정상기의 1/6
#   T2N TO2311FB3414  5.6~8.1
#
# 즉 이 검사는 7 MB/s 급 개체는 잡지만, 쓰기가 멀쩡한데 초기화·펌웨어 설치가
# 실패하는 개체는 못 잡는다. 저장소 불량을 이 항목 하나로 배제하지 말 것.
WRITE_TEST_MB = 64
SLOW_WRITE_FAIL = 10.0
SLOW_WRITE_WARN = 20.0
HEALTHY_WRITE_REF = "같은 모델 정상기 실측 46 MB/s"


def write_speed_mbs(dd_output: str) -> float | None:
    """dd 출력에서 실제 소요 시간을 뽑아 MB/s 를 계산한다.

    출력하는 속도 문자열은 구현마다 단위가 달라(toybox 'M/s', coreutils 'MB/s')
    믿지 않고, 전송량과 초만 써서 직접 계산한다.
    """
    if "records out" not in dd_output:
        return None
    match = re.search(r"copied,\s*([\d.]+)\s*s", dd_output)
    if not match:
        return None
    seconds = float(match.group(1))
    return WRITE_TEST_MB / seconds if seconds > 0 else None


class StorageTest(DiagnosticTest):
    id = "system.storage"
    name = "저장소 (eMMC/UFS)"
    category = Category.SYSTEM
    description = "내장 저장소 용량, 사용률, 수명, 실제 쓰기 속도, SD카드 인식을 확인합니다."
    timeout = 200.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        df = adb.shell(serial, "df -h /data", timeout=20.0)
        raw.append(df.stdout)

        # 기기에 따라 /data 요청이 /storage/emulated/... 로 매핑되어 나오므로
        # 마운트 경로로 찾지 말고 헤더 다음의 첫 데이터 행을 쓴다.
        for line in df.stdout.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("Filesystem"):
                continue
            parts = stripped.split()
            if len(parts) < 5:
                continue
            size, used, avail, percent = parts[1], parts[2], parts[3], parts[4]
            pct = to_int(percent.rstrip("%"))
            if pct is None:
                continue
            if pct >= 95:
                st, note = Status.WARN, "여유 공간 부족 — 동작 불안정의 원인이 될 수 있습니다"
            else:
                st, note = Status.PASS, ""
            result.add(
                "내부 저장소",
                f"{used} / {size} 사용 ({percent}, 여유 {avail})",
                st,
                note or f"마운트: {parts[-1]}",
            )
            break

        # eMMC 수명 (있는 기기만)
        life_a = adb.read_file(serial, "/sys/block/mmcblk0/device/life_time").strip()
        pre_eol = adb.read_file(serial, "/sys/block/mmcblk0/device/pre_eol_info").strip()
        raw.append(f"life_time: {life_a}\npre_eol_info: {pre_eol}")

        if life_a:
            # 0x01 = 0~10% 소모, 0x02 = 10~20% ... 각 단계 10%
            values = life_a.split()
            try:
                worst = max(int(v, 16) for v in values if v)
                consumed = worst * 10
                if consumed >= 80:
                    st, note = Status.FAIL, "eMMC 수명이 거의 소진되었습니다 — 교체 검토"
                elif consumed >= 50:
                    st, note = Status.WARN, "eMMC 수명 절반 이상 소모"
                else:
                    st, note = Status.PASS, ""
                result.add("eMMC 수명", f"약 {consumed - 10}~{consumed}% 소모", st, note)
            except ValueError:
                pass

        if pre_eol:
            eol_map = {
                "0x01": ("정상", Status.PASS),
                "0x02": ("경고 (80% 소모)", Status.WARN),
                "0x03": ("긴급 (90% 소모)", Status.FAIL),
            }
            key = pre_eol.lower() if pre_eol.lower().startswith("0x") else f"0x0{pre_eol}"
            text, st = eol_map.get(key, (pre_eol, Status.INFO))
            result.add("eMMC 수명 경고", text, st)

        # --- 실제 쓰기 속도 ---------------------------------------------------
        # 용량만 봐서는 수명이 다한 eMMC 를 못 잡는다. life_time/pre_eol_info 는
        # user 빌드에서 대부분 permission denied 라 직접 써 보는 수밖에 없다.
        # 실측(incar T2N / TO2311FB3414): 5.6~8.1 MB/s. 초기화가 다른 단말의
        # 2~3배 걸리고 펌웨어 설치가 반복 실패하던 기기인데 용량만 보던 기존
        # 코드는 '저장소 정상' 을 냈다.
        dd_out = adb.shell(
            serial,
            f"cd /data/local/tmp && dd if=/dev/zero of=_wspeed.bin bs=1M "
            f"count={WRITE_TEST_MB} conv=fsync 2>&1; sync; rm -f _wspeed.bin",
            timeout=150.0,
        )
        raw.append(dd_out.stdout)
        speed = write_speed_mbs(dd_out.stdout)

        if speed is None:
            result.add(
                "순차 쓰기 속도",
                "측정 실패",
                Status.WARN,
                "/data/local/tmp 에 쓰지 못했거나 시간이 초과됐습니다 — "
                "그 자체가 저장소 이상 신호일 수 있습니다",
            )
        elif speed < SLOW_WRITE_FAIL:
            result.add(
                "순차 쓰기 속도",
                f"{speed:.1f} MB/s",
                Status.FAIL,
                f"{HEALTHY_WRITE_REF}. 수명 소진 또는 불량 블록입니다 "
                "— 초기화 지연, 펌웨어 설치 실패, 부팅 불안정의 원인입니다",
            )
        elif speed < SLOW_WRITE_WARN:
            result.add(
                "순차 쓰기 속도",
                f"{speed:.1f} MB/s",
                Status.WARN,
                "느립니다. 같은 모델의 정상 기기와 값을 비교해 판단하세요",
            )
        else:
            result.add("순차 쓰기 속도", f"{speed:.1f} MB/s", Status.PASS)

        # 저장소 종류
        for name in ("mmcblk0", "sda"):
            model = adb.read_file(serial, f"/sys/block/{name}/device/name").strip()
            if model:
                kind = "eMMC" if name.startswith("mmcblk") else "UFS"
                result.add("저장소 모델", f"{model} ({kind})", Status.INFO)
                break

        # SD 카드
        sd = adb.shell(serial, "sm list-volumes public 2>/dev/null", timeout=15.0)
        raw.append(sd.stdout)
        if sd.stdout.strip():
            mounted = "mounted" in sd.stdout
            result.add(
                "SD 카드",
                "삽입·마운트됨" if mounted else "슬롯 인식됨 (카드 없음)",
                Status.PASS if mounted else Status.INFO,
            )

        # 메모리
        meminfo = adb.read_file(serial, "/proc/meminfo")
        raw.append(meminfo[:1500])
        mem = {}
        for line in meminfo.splitlines():
            key, _, value = line.partition(":")
            kb = to_int(value.strip().split()[0]) if value.strip() else None
            if kb is not None:
                mem[key.strip()] = kb
        if "MemTotal" in mem and "MemAvailable" in mem:
            total_gb = mem["MemTotal"] / 1024 / 1024
            avail_gb = mem["MemAvailable"] / 1024 / 1024
            used_pct = (1 - mem["MemAvailable"] / mem["MemTotal"]) * 100
            result.add(
                "RAM",
                f"{total_gb:.2f} GB 중 {used_pct:.0f}% 사용 (여유 {avail_gb:.2f} GB)",
                Status.PASS,
            )

        result.raw = "\n\n".join(r for r in raw if r.strip())
        result.status = result.worst()
        result.summary = (
            "저장소 정상" if result.status in (Status.PASS, Status.INFO) else "저장소 확인 필요"
        )
        if result.status is Status.FAIL:
            result.summary = "저장소 불량"
            result.advice = (
                "eMMC 수명 소진·불량 블록은 초기화 지연, 펌웨어 설치 실패, 부팅 불안정, "
                "데이터 손상으로 이어집니다. 기판 교체를 검토하세요."
            )
        return result


class KernelLogTest(DiagnosticTest):
    id = "system.kernel"
    name = "커널 로그 하드웨어 오류"
    category = Category.SYSTEM
    description = (
        "커널·시스템 로그에서 I2C 실패, 전원 이상, 부품 probe 실패 등 "
        "PCB 결함과 직결되는 오류를 찾아냅니다."
    )
    timeout = 60.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        # dmesg (권한이 없으면 빈 결과)
        dmesg = adb.shell(serial, "dmesg 2>/dev/null | tail -600", timeout=35.0)
        raw.append(dmesg.stdout)

        # logcat 커널/에러 버퍼
        logcat = adb.shell(
            serial, "logcat -d -b main,system,crash -v brief *:E 2>/dev/null | tail -400",
            timeout=35.0,
        )
        raw.append(logcat.stdout)

        # 양산(user) 빌드는 shell 의 커널 링버퍼 접근을 SELinux 로 막는다
        # (dmesg -> klogctl: Permission denied, logcat -b kernel 도 0줄,
        #  /sys/fs/pstore 와 /proc/last_kmsg 도 막히거나 없음).
        # root 없이 남는 유일한 커널 로그가 dropbox 의 SYSTEM_LAST_KMSG 다.
        # 짧지만 초기 부팅 구간과 재시작 직전 메시지가 들어 있어 probe 실패·패닉이 잡힌다.
        last_kmsg = extract_last_kmsg(
            adb.shell(serial, "dumpsys dropbox --print SYSTEM_LAST_KMSG", timeout=40.0).stdout
        )
        raw.append(last_kmsg)

        result.raw = "\n\n===== logcat =====\n\n".join(r for r in raw if r.strip())

        # PCB 결함 패턴은 커널 출력에만 적용한다. logcat *:E 에는 벤더 HAL의
        # 정상 capability 협상 로그가 매 부팅 쌓이는데, 그걸 기판 결함으로 올리면
        # 멀쩡한 기기를 불량으로 만든다.
        # 실측(Unisoc sp9863a / ITAB X40L Plus): WiFi 는 AP 10개·-57dBm 정상인데
        # WifiHAL 의 "Failed to get wifi Capabilities, error: -3" 류 6줄이 잡혀
        # '무선 모듈 오류 → 모듈 전원·32.768kHz 클럭 점검' 이 떴다.
        # logcat 은 raw 기록과 크래시 판정(RuntimeTest)용으로만 남긴다.
        kernel_text = dmesg.stdout + "\n" + last_kmsg
        limited = not dmesg.stdout.strip()

        if not kernel_text.strip():
            result.status = Status.SKIP
            result.summary = "커널 로그에 접근할 수 없습니다 (권한 제한)."
            result.advice = (
                "dmesg 가 막혔고 dropbox 에도 커널 로그가 없는 기기입니다. "
                "다른 진단 항목의 결과로 판정하세요."
            )
            return result

        hits, advice_for = scan_hw_errors(kernel_text)

        if limited:
            result.add(
                "검사 범위",
                "직전 부팅 커널 로그만 (dmesg 차단)",
                Status.INFO,
                "양산(user) 빌드라 shell 에서 커널 링버퍼를 읽을 수 없습니다 "
                "(dmesg·logcat -b kernel·pstore 전부 차단). dropbox 에 남은 직전 "
                "부팅 로그만 검사했습니다 — 전 구간 검사는 userdebug 빌드나 root 가 필요합니다",
            )

        if not hits:
            # '검사 범위' 는 안내용 INFO 라 worst() 로 잡으면 PASS 를 덮어버린다
            result.status = Status.PASS
            result.summary = (
                "직전 부팅 커널 로그에 하드웨어 오류 없음"
                if limited
                else "하드웨어 관련 커널 오류 없음"
            )
            result.add("하드웨어 오류", "발견되지 않음", Status.PASS)
            return result

        # 심각도 구분 — 보호 회로 동작과 probe 실패는 FAIL
        for kind, lines in hits.items():
            st = Status.FAIL if kind in CRITICAL_HW_ERRORS else Status.WARN
            sample = lines[0][:160] if lines else ""
            result.add(
                kind,
                f"{len(lines)}건 발견",
                st,
                f"{advice_for.get(kind, '')}\n예: {sample}",
            )

        result.status = result.worst()
        result.summary = f"하드웨어 관련 오류 {len(hits)}종 발견"
        result.advice = "\n".join(
            f"· {kind}: {advice_for[kind]}" for kind in hits if kind in advice_for
        )
        return result


class RuntimeTest(DiagnosticTest):
    id = "system.runtime"
    name = "시스템 안정성"
    category = Category.SYSTEM
    description = (
        "부팅 원인 이력, 커널 패닉, 시스템 크래시를 확인합니다. "
        "'갑자기 꺼짐·재부팅'으로 재입고될 기판을 미리 걸러내는 항목입니다."
    )
    timeout = 90.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        # 부팅 원인 — 비정상 리셋 추적
        reason = ""
        for prop in (
            "ro.boot.bootreason",
            "ro.boot.boot_reason",
            "sys.boot.reason",
            "ro.boot.alarmboot",
        ):
            value = adb.getprop(serial, prop)
            if value:
                reason = value
                break
        raw.append(f"bootreason: {reason}")

        if reason:
            abnormal = is_abnormal_boot(reason)
            st = Status.WARN if abnormal else Status.PASS
            note = "비정상 리셋입니다 — 전원부/열 문제를 의심하세요" if abnormal else ""
            result.add("마지막 부팅 원인", reason, st, note)

        # --- 부팅 이력 전체 (예후 판정의 핵심) --------------------------------
        # 마지막 한 번의 부팅 원인보다 누적 이력이 기판 상태를 훨씬 잘 말해준다.
        # persist.sys.boot.reason.history 는 root 없이 읽히고 부팅마다 한 줄 쌓인다.
        #
        # 주의: persist.* 와 dropbox 는 /data 에 살아서 초기화하면 전부 사라진다.
        #       AS 접수 기기는 반드시 초기화 '전에' 이 항목을 먼저 돌릴 것.
        history_raw = adb.getprop(serial, "persist.sys.boot.reason.history")
        raw.append(f"boot history:\n{history_raw}")
        history = parse_boot_history(history_raw)

        # 초기화 지점 — 이력이 여기서 잘린다. RTC 가 안 잡힌 부팅은 시각이 8 처럼
        # 말이 안 되는 값으로 남으므로(실측 TO2209FB215222N) 그럴듯할 때만 표시한다.
        reset_at = None
        for reason_text, timestamp in history:
            if "factory_reset" not in reason_text.lower():
                continue
            reset_at = ""
            if timestamp and timestamp > 1_000_000_000:
                reset_at = f" ({datetime.fromtimestamp(timestamp):%Y-%m-%d %H:%M})"
            break
        if not history:
            # 사용자 결정(2026-08-06): 이력이 아예 빈 경우는 INFO 로 조용히 둔다.
            # 새 기기·방금 초기화한 기기가 전부 '주의'로 떠서 진짜 문제에 둔감해지는
            # 쪽이 더 해롭다고 판단. 초기화 '흔적'이 남은 경우는 아래에서 WARN 유지.
            result.add(
                "비정상 재부팅 이력",
                "기록 없음",
                Status.INFO,
                "초기화 직후이거나 이력이 지워진 기기입니다 — 이 항목으로는 판정할 수 없습니다",
            )
        else:
            bad = [reason_text for reason_text, _ in history if is_abnormal_boot(reason_text)]
            if bad:
                detail = ", ".join(f"{k} {v}회" for k, v in Counter(bad).most_common())
                result.add(
                    "비정상 재부팅 이력",
                    f"{len(bad)}회 / 기록된 부팅 {len(history)}회 — {detail}",
                    Status.FAIL,
                    "기기가 스스로 죽어서 재시작한 기록입니다. 매장에서 "
                    "'갑자기 꺼짐/재부팅/멈춤'으로 이어지는 기판입니다 — "
                    "전원부와 열 경로를 점검하고, 재발하면 기판 교체를 검토하세요",
                )
            elif reset_at is not None:
                # 초기화가 이력에 보이면 그 이전 기록은 /data 와 함께 지워져 없다.
                # 남은 것은 초기화 이후 부팅뿐이라 '비정상 없음'은 아무것도 보증하지
                # 못한다. 실측(TO2209FB215222N): 이력이 reboot / shutdown,userrequested
                # / reboot,factory_reset 3건뿐인데 셋 다 정상 사유라 PASS 가 났고,
                # 그게 '전원 꺼짐 이력 없음'으로 읽혔다. 예후 판정의 핵심 항목에서
                # 나오는 거짓 안심이라 반드시 판정 불가로 남긴다.
                result.add(
                    "비정상 재부팅 이력",
                    f"판정 불가 — 초기화로 이력이 잘림{reset_at} (남은 부팅 {len(history)}회)",
                    Status.WARN,
                    "초기화 이후 기록만 남아 있습니다. 초기화 전 '갑자기 꺼짐/재부팅' "
                    "이력은 복구할 수 없습니다 — 이 항목으로는 전원 꺼짐 예후를 "
                    "판정할 수 없습니다. 발열·저장소·전원부 실측 항목으로 판단하세요.",
                )
            else:
                result.add(
                    "비정상 재부팅 이력",
                    f"없음 (기록된 부팅 {len(history)}회 모두 정상)",
                    Status.PASS,
                )
            # 리커버리 진입 · 전원 꺼짐 횟수 (2026-11-24 사용자 요청)
            events = boot_event_counts(history)
            if events["recovery"]:
                # 초기화도 리커버리를 거친다 — 초기화 흔적이 있으면 그 때문일 수 있어 불합격으로 안 친다
                result.add(
                    "리커버리 모드 진입", f"{events['recovery']}회",
                    Status.INFO if reset_at is not None else Status.WARN,
                    "초기화 과정일 수 있습니다" if reset_at is not None
                    else "초기화 없이 리커버리로 들어간 기록 — 부팅 실패·업데이트 실패를 의심하세요",
                )
            if events["power_loss"] or events["battery"]:
                # 논배터리 기종은 매장에서 전원 플러그만 뽑아도 이렇게 남는다 — 기준값이 없어 정보로만 (절대 규칙 5)
                result.add(
                    "전원 꺼짐 기록",
                    f"정상 종료 없이 꺼짐 {events['power_loss']}회 · 배터리 부족 종료 {events['battery']}회",
                    Status.INFO,
                    "전원 플러그를 뽑아도 남습니다 — 많으면 매장 전원·충전 경로를 확인하세요",
                )

        # 커널 패닉 기록
        panic = adb.read_file(serial, "/sys/fs/pstore/console-ramoops")
        if not panic:
            panic = adb.read_file(serial, "/proc/last_kmsg")
        if not panic:
            # pstore 는 user 빌드에서 대부분 permission denied 이고 last_kmsg 는
            # 아예 없는 기기가 많다. 같은 내용이 dropbox 의 SYSTEM_LAST_KMSG 로
            # 남아 dumpsys 로는 읽힌다 (실측: ITAB X40L Plus / Unisoc sp9863a).
            # dumpsys 출력에는 'Drop box contents: N entries / ... / Searching for: ...'
            # 헤더가 엔트리가 0건이어도 항상 붙는다. 원본을 그대로 쓰면 panic.strip()
            # 이 참이 되어 '기록 있음(패닉 없음)' 이라는 거짓 안심이 나온다.
            # 실측(TO2209FB215222N): SYSTEM_LAST_KMSG 가 '(No entries found.)' 인데도
            # '기록 있음'으로 표시됐다. 헤더의 태그 이름에 'watchdog' 이 섞이면
            # 없는 패닉을 잡을 위험도 있다. 본문만 남기는 헬퍼를 반드시 거친다.
            panic = extract_last_kmsg(
                adb.shell(
                    serial, "dumpsys dropbox --print SYSTEM_LAST_KMSG", timeout=40.0
                ).stdout
            )
        raw.append(panic[:2000])
        if panic.strip():
            has_panic = bool(PANIC_PATTERN.search(panic))
            result.add(
                "이전 부팅 커널 로그",
                "패닉 흔적 있음" if has_panic else "기록 있음 (패닉 없음)",
                Status.FAIL if has_panic else Status.INFO,
                "직전 부팅에서 커널 패닉이 발생했습니다 — 하드웨어 결함 가능성이 높습니다"
                if has_panic
                else "",
            )
        else:
            # 절대 규칙 6 — '이상 없음'과 '볼 수 없었음'을 구분해서 적는다.
            result.add(
                "이전 부팅 커널 로그",
                "기록 없음 — 판정 불가",
                Status.INFO,
                "이 기기에서 읽을 수 있는 커널 로그가 없습니다 "
                "(dmesg·logcat -b kernel·pstore 차단 + dropbox 에 SYSTEM_LAST_KMSG 없음). "
                "커널 패닉 여부는 이 항목으로 판정할 수 없습니다",
            )

        # --- dropbox 누적 기록 -----------------------------------------------
        # 위 패닉 판정은 직전 부팅 한 번분이다. dropbox 목록에는 초기화 전까지의
        # 멈춤·재시작 기록이 시각과 함께 쌓여 있어 '얼마나 자주 죽었나'가 보인다.
        # 주의: RTC 가 부팅마다 되돌아가는 개체(TO2209FB215222N)는 같은 시각으로 덮여
        # 기록이 안 늘어난다 — 0건이 곧 정상은 아니다.
        listing = adb.shell(serial, "dumpsys dropbox", timeout=40.0).stdout
        raw.append(listing[:3000])
        dropbox = parse_dropbox_list(listing)
        if not dropbox:
            result.add(
                "dropbox 누적 기록", "없음 — 판정 불가", Status.INFO,
                "초기화 직후이거나 기록을 읽지 못했습니다",
            )
        for tag, (label, st, note) in DROPBOX_TAGS.items():
            stamps = dropbox.get(tag)
            if not stamps:
                continue
            result.add(
                label,
                f"{len(stamps)}건 (최근 {max(stamps)})",
                st,
                note,
            )

        # 최근 크래시
        crash = adb.shell(serial, "logcat -d -b crash -t 200 2>/dev/null", timeout=25.0)
        raw.append(crash.stdout)
        fatal = len(re.findall(r"FATAL EXCEPTION|signal \d+ \(SIG", crash.stdout))
        if fatal:
            # 앱 크래시는 대부분 소프트웨어 문제이므로 하드웨어 판정을 흐리지 않게 정보로 남긴다
            result.add(
                "앱/시스템 크래시",
                f"{fatal}건",
                Status.WARN if fatal >= 10 else Status.INFO,
                "소프트웨어 문제인 경우가 대부분입니다. "
                "다수 반복되면 메모리·저장소 이상도 의심하세요",
            )
        else:
            result.add("앱/시스템 크래시", "없음", Status.PASS)

        # CPU 코어 수 — 코어 누락은 AP 이상 신호
        cpus = adb.read_file(serial, "/sys/devices/system/cpu/present").strip()
        online = adb.read_file(serial, "/sys/devices/system/cpu/online").strip()
        raw.append(f"cpu present: {cpus}, online: {online}")
        if cpus:
            result.add(
                "CPU 코어",
                f"전체 {cpus} / 활성 {online}",
                Status.PASS if cpus == online else Status.INFO,
                "" if cpus == online else "일부 코어가 절전 상태일 수 있습니다 (정상적인 경우가 많음)",
            )

        result.raw = "\n\n".join(r for r in raw if r.strip())
        result.status = result.worst()
        if any(f.status is Status.FAIL for f in result.findings):
            result.summary = "시스템 이상 이력 있음 — 하드웨어 결함 가능성"
        elif reset_at is not None:
            # 초기화로 이력이 잘린 기기에 '정상'을 붙이면 안 된다. 이상이 없었던 게
            # 아니라 볼 것이 없었을 뿐이다 (절대 규칙 6).
            result.summary = "초기화로 부팅 이력이 잘림 — 전원 꺼짐 예후 판정 불가"
        elif any(
            f.status is Status.WARN and f.label in {v[0] for v in DROPBOX_TAGS.values()}
            for f in result.findings
        ):
            # 판정은 '주의'인데 요약이 '정상'이면 엔지니어는 요약을 믿는다 — 모순 금지
            result.summary = "시스템 멈춤·재시작 기록 있음 — 반복 여부 확인 필요"
        elif any(f.status is Status.WARN and f.label == "리커버리 모드 진입" for f in result.findings):
            result.summary = "초기화 없이 리커버리 모드로 들어간 기록 있음"
        elif fatal:
            result.summary = f"앱 크래시 {fatal}건 (하드웨어 이상 징후는 없음)"
        else:
            result.summary = "시스템 안정성 정상"
        return result
