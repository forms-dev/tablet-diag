"""무선 통신 진단 — WiFi, 블루투스, GPS."""

from __future__ import annotations

import json
import re
import shlex
import sys
import time
from pathlib import Path

from ..adb import Adb, ShellResult
from .base import Category, DiagnosticTest, Status, TestResult, to_int
from .interactive import tap_text

INVALID_MACS = {"", "00:00:00:00:00:00", "02:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"}

# BT 스택 콜드 스타트 대기 (1초 간격 폴링 횟수)
BT_ENABLE_POLLS = 8


def _bluetooth_on(dump: str) -> bool:
    """dumpsys bluetooth_manager 출력에서 어댑터가 켜졌는지 판정."""
    return bool(re.search(r"enabled:\s*true", dump)) or "STATE_ON" in dump

# cmd wifi list-scan-results 한 줄:
#   5a:86:94:23:b9:20   5745   -72   81.922   FormsGuset5G   [WPA2-PSK-CCMP][ESS]
_SCAN_ROW = re.compile(
    r"^\s*(?P<bssid>(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2})\s+"
    r"(?P<freq>\d{4})\s+"
    r"(?P<rssi>-?\d{1,3})\s+"
    r"(?P<age>[\d.]+)\s+"
    r"(?P<rest>.*)$"
)


def _parse_scan_results(text: str) -> list[dict]:
    """스캔 결과 표를 파싱한다. SSID에 공백이 있을 수 있으므로 뒤쪽 Flags를 잘라낸다."""
    networks: list[dict] = []
    for line in text.splitlines():
        match = _SCAN_ROW.match(line)
        if not match:
            continue
        rest = match.group("rest").rstrip()
        # Flags는 항상 대괄호로 시작하므로 그 앞까지가 SSID
        bracket = rest.find("[")
        ssid = (rest[:bracket] if bracket > 0 else rest).strip()
        try:
            rssi = int(match.group("rssi"))
            freq = int(match.group("freq"))
        except ValueError:
            continue
        if not (-120 <= rssi <= 0):
            continue
        networks.append(
            {
                "bssid": match.group("bssid").lower(),
                "freq": freq,
                "rssi": rssi,
                "ssid": ssid,
                "flags": rest[bracket:] if bracket > 0 else "",
            }
        )
    return networks


# 자동 연결할 사내 WiFi. 비밀번호가 코드에 박히지 않게 파일로 둔다.
# 배포본(exe)은 exe 옆, 소스 실행은 프로젝트 루트 — exe 안쪽(_internal)에는 두지 않는다.
WIFI_CONFIG = next(
    (p for p in (Path(sys.argv[0]).resolve().parent / "wifi.json",
                 Path(__file__).resolve().parents[2] / "wifi.json") if p.is_file()),
    Path(sys.argv[0]).resolve().parent / "wifi.json",
)
_CONNECTED = re.compile(r'Wifi is connected to "?([^"\n,]+)')
_LINK_RSSI = re.compile(r"RSSI:\s*(-?\d+)")


def load_wifi_config() -> dict | None:
    try:
        cfg = json.loads(WIFI_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return cfg if cfg.get("ssid") else None


def connect_wifi(adb: Adb, serial: str, ssid: str, password: str) -> str:
    """cmd wifi connect-network 로 붙고 연결된 뒤의 `cmd wifi status` 를 돌려준다(실패 시 "")."""
    security = f"wpa2 {shlex.quote(password)}" if password else "open"
    adb.shell(serial, f"cmd wifi connect-network {shlex.quote(ssid)} {security}", timeout=20.0)
    # DHCP 까지 끝나야 connected 로 뜬다 — 기기마다 수 초 걸린다
    for _ in range(15):
        time.sleep(1.0)
        status = adb.shell(serial, "cmd wifi status", timeout=15.0).stdout
        match = _CONNECTED.search(status)
        if match and match.group(1).strip() == ssid:
            return status
    return ""


# 한 번 스캔은 채널을 다 못 돌고 끝나는 일이 있어 AP 수가 회차마다 들쭉날쭉하다.
# AP 수를 개체 간 비교 지표로 쓰려면 여러 번 돌려 합쳐야 한다.
SCAN_ROUNDS = 3


def merge_scans(rounds: list[list[dict]]) -> list[dict]:
    """여러 회차 스캔을 BSSID 로 합친다. 같은 AP 는 가장 강하게 잡힌 값을 남긴다."""
    merged: dict[str, dict] = {}
    for networks in rounds:
        for network in networks:
            seen = merged.get(network["bssid"])
            if seen is None or network["rssi"] > seen["rssi"]:
                merged[network["bssid"]] = network
    return list(merged.values())


def _rssi_status(rssi: int) -> Status:
    if rssi >= -60:
        return Status.PASS
    if rssi >= -75:
        return Status.INFO
    return Status.INFO


def _rssi_bar(rssi: int) -> str:
    """-30dBm(최상) ~ -95dBm(최악) 을 5칸 막대로."""
    level = max(0, min(5, round((rssi + 95) / 13)))
    return "█" * level + "░" * (5 - level)


class WifiTest(DiagnosticTest):
    id = "radio.wifi"
    name = "WiFi (무선랜)"
    category = Category.RADIO
    description = "WiFi 칩 인식, MAC 주소, 실제 스캔을 수행해 RF 수신 성능까지 확인합니다."
    timeout = 90.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        # --- WiFi 켜기 ---
        # user 빌드에서는 /sys, ip 명령이 모두 막혀 있으므로 cmd wifi 로만 판단한다.
        status = adb.shell(serial, "cmd wifi status", timeout=15.0)
        raw.append(status.stdout)
        enabled = "Wifi is enabled" in status.stdout

        if not enabled:
            adb.shell(serial, "svc wifi enable", timeout=12.0)
            time.sleep(3.0)
            status = adb.shell(serial, "cmd wifi status", timeout=15.0)
            raw.append(status.stdout)
            enabled = "Wifi is enabled" in status.stdout

        result.add(
            "WiFi 활성화",
            "켜짐" if enabled else "꺼짐",
            Status.PASS if enabled else Status.WARN,
            "" if enabled else "WiFi를 자동으로 켜지 못했습니다 — 태블릿에서 직접 켠 뒤 다시 검사하세요",
        )

        if not enabled:
            result.raw = "\n\n".join(r for r in raw if r.strip())
            result.status = Status.WARN
            result.summary = "WiFi가 꺼져 있어 판정할 수 없습니다."
            result.advice = "태블릿에서 WiFi를 켠 뒤 이 항목을 다시 검사해 주세요."
            return result

        # --- 사내 WiFi 자동 연결 ---
        cfg = load_wifi_config()
        joined = ""  # 요약 줄에 '연결 AP 감도'를 넣는다 — 현장 화면에서 숫자로 보이게 (2026-11-20)
        if cfg is None:
            result.add("자동 연결", "설정 없음", Status.INFO, f"{WIFI_CONFIG.name} 에 ssid/password 를 적으면 자동 연결합니다")
        else:
            ssid = cfg["ssid"]
            match = _CONNECTED.search(status.stdout)
            linked = status.stdout if match and match.group(1).strip() == ssid else ""
            if not linked:
                linked = connect_wifi(adb, serial, ssid, cfg.get("password", ""))
            if linked:
                status = ShellResult("cmd wifi status", linked)  # 아래 '현재 연결'이 연결 후 상태를 보게
                raw.append(linked)
                rssi = _LINK_RSSI.search(linked)
                joined = ssid
                if rssi and rssi.group(1) == "0":
                    rssi = None  # 막 붙은 직후엔 0 이 찍힌다(05572 실측) — 아래 스캔 목록 값으로 대신한다
                result.add("자동 연결", f"{ssid} 연결됨" + (f" ({rssi.group(1)} dBm)" if rssi else ""), Status.PASS)
            else:
                result.add(
                    "자동 연결", f"{ssid} 연결 실패", Status.WARN,
                    "AP 가 가까운데도 안 붙으면 비밀번호·안테나를 확인하세요. "
                    "cmd wifi connect-network 는 Android 11 이상에서만 됩니다",
                )

        # --- 스캔 ---
        rounds: list[list[dict]] = []
        for _ in range(SCAN_ROUNDS):
            scan = adb.shell(serial, "cmd wifi start-scan", timeout=15.0)
            raw.append(scan.stdout)
            time.sleep(4.0)
            results = adb.shell(serial, "cmd wifi list-scan-results", timeout=25.0)
            raw.append(results.stdout)
            rounds.append(_parse_scan_results(results.stdout))

        networks = merge_scans(rounds)
        if not networks:
            # 구버전 폴백
            dump = adb.shell(
                serial, "dumpsys wifi | grep -A 40 -i 'scan results'", timeout=25.0
            )
            raw.append(dump.stdout)
            networks = _parse_scan_results(dump.stdout)

        if networks:
            best = max(n["rssi"] for n in networks)
            # 절대 RSSI만으로는 '먼 AP'와 '안테나 불량'을 구분할 수 없다.
            # 스캔이 되는 것 자체가 RF 경로 정상의 증거이므로, 매우 낮을 때만 주의로 올린다.
            if best >= -70:
                st, note = Status.PASS, "수신 감도 양호"
            elif best >= -85:
                st, note = (
                    Status.PASS,
                    "AP와의 거리에 따라 정상 범위입니다. "
                    "정확한 비교는 같은 자리에서 정상 기기와 대조하세요",
                )
            else:
                st, note = (
                    Status.WARN,
                    "가장 강한 AP도 매우 약합니다 — 안테나 미체결/단선 의심. "
                    "같은 자리에서 정상 기기와 대조해 보세요",
                )
            # AP 수 기준값은 아직 없다 — 장소마다 다르므로 같은 자리의 정상기와 비교한다.
            # 기준 없이 '적다'로 FAIL 을 내지 않는다(절대 규칙 5).
            result.add(
                "검색된 AP 수",
                f"{len(networks)} 개",
                Status.PASS,
                f"{SCAN_ROUNDS}회 스캔 합산 (회차별 {' / '.join(str(len(r)) for r in rounds)}). "
                "같은 자리 정상기보다 확연히 적으면 안테나 체결·RF 단을 의심하세요",
            )
            result.add("최대 수신 감도", f"{best} dBm", st, note)

            g24 = sum(1 for n in networks if n["freq"] < 4900)
            g5 = len(networks) - g24
            result.add(
                "대역별 AP 수",
                f"2.4GHz {g24}개 · 5GHz {g5}개",
                Status.INFO,
                "한쪽 대역만 0개면 그 대역 안테나 경로를 의심하세요 (주변에 그 대역 AP 가 있을 때)",
            )

            # 감도 순으로 AP 목록을 그대로 보여준다
            for network in sorted(networks, key=lambda n: -n["rssi"]):
                band = "5GHz" if network["freq"] >= 4900 else "2.4GHz"
                bar = _rssi_bar(network["rssi"])
                result.add(
                    network["ssid"] or "(숨김 SSID)",
                    f"{network['rssi']} dBm  {bar}",
                    _rssi_status(network["rssi"]),
                    f"{band} · {network['freq']} MHz · {network['bssid']}",
                )
        else:
            result.add(
                "검색된 AP 수",
                "0 개",
                Status.FAIL,
                "주변에 AP가 있는데도 검색되지 않으면 안테나 또는 RF 단 불량입니다",
            )

        # --- 연결 상태 ---
        if "Wifi is connected to" in status.stdout:
            ssid = re.search(r'Wifi is connected to "?([^"\n,]+)', status.stdout)
            result.add("현재 연결", ssid.group(1).strip() if ssid else "연결됨", Status.INFO)

        # --- MAC (읽히면 표시, 막혀 있으면 참고 항목) ---
        mac = ""
        link = adb.shell(
            serial, "ip link show wlan0 2>/dev/null || ifconfig wlan0 2>/dev/null", timeout=12.0
        )
        raw.append(link.stdout)
        mac_match = re.search(r"(?:link/ether|HWaddr)\s+([0-9a-fA-F:]{17})", link.stdout)
        if mac_match:
            mac = mac_match.group(1).lower()
        if not mac:
            mac = adb.read_file(serial, "/sys/class/net/wlan0/address").strip().lower()

        if mac and mac not in INVALID_MACS and len(mac) == 17:
            result.add("MAC 주소", mac.upper(), Status.PASS)
        else:
            result.add(
                "MAC 주소",
                "확인 불가",
                Status.INFO,
                "일반 셸 권한으로는 읽을 수 없습니다 (기기 제한). 스캔이 되면 RF는 정상입니다",
            )

        result.raw = "\n\n".join(r for r in raw if r.strip())
        result.status = result.worst()
        if result.status is Status.FAIL:
            result.summary = "WiFi 수신 불량"
            result.advice = "안테나 케이블 체결 상태와 RF 매칭 회로, 모듈 실장을 점검하세요."
        elif networks:
            best = max(n["rssi"] for n in networks)
            # 계산기 테스트 모드 WIFI test 와 같은 정보(잡힌 AP 수·신호 세기)를 한 줄로
            result.summary = f"AP {len(networks)}개 · 최대 {best} dBm"
            mine = [n["rssi"] for n in networks if joined and n["ssid"] == joined]
            if mine:
                result.summary += f" · {joined} {max(mine)} dBm"
        else:
            result.summary = "WiFi 확인 필요"
        return result


class BluetoothTest(DiagnosticTest):
    id = "radio.bluetooth"
    name = "블루투스"
    category = Category.RADIO
    description = "블루투스 칩 인식, MAC 주소, 활성화 상태를 확인합니다."
    timeout = 70.0

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        raw: list[str] = []

        dump = adb.shell(serial, "dumpsys bluetooth_manager", timeout=25.0)
        was_on = _bluetooth_on(dump.stdout)

        # 꺼져 있으면 켜서 칩과 MAC 을 실제로 확인한다. 안 켜고 넘기면
        # '판정 보류'만 남아 엔지니어가 손으로 다시 켜고 재검해야 한다.
        #
        # svc bluetooth enable 이 아무 말 없이 아무 일도 안 하는 빌드가 있다
        # (Unisoc sp9863a / Android 11 실측 — disable 도 똑같이 무반응이라
        #  어느 쪽이 먹었는지 A/B 로 가릴 수 없었다). 그래서 인텐트도 함께 던지고,
        # 고정 대기 대신 폴링한다 — 스택 콜드 스타트는 기기마다 수 초씩 걸린다.
        if not was_on:
            adb.shell(serial, "svc bluetooth enable", timeout=12.0)
            adb.shell(
                serial,
                "am start -a android.bluetooth.adapter.action.REQUEST_ENABLE",
                timeout=12.0,
            )
            # 인텐트는 '허용' 확인창을 띄울 뿐이다 — 앱에서 누를 게 없어야 하므로 대신 누른다
            # (2026-11-19 T2N TN2511TT16246: svc 무반응 + 확인창 방치로 '판정 보류' 불합격이 났었다)
            time.sleep(2.0)
            tap_text(adb, serial, {"allow", "허용", "ok", "확인", "yes", "예"})
            for _ in range(BT_ENABLE_POLLS):
                time.sleep(1.0)
                dump = adb.shell(serial, "dumpsys bluetooth_manager", timeout=25.0)
                if _bluetooth_on(dump.stdout):
                    break
            else:
                # 태블릿에 확인 대화상자가 뜬 채로 방치되지 않게 치운다
                adb.shell(serial, "input keyevent KEYCODE_BACK", timeout=10.0)

        raw.append(dump.stdout)

        if not dump.stdout.strip():
            result.status = Status.SKIP
            result.summary = "블루투스 서비스 정보를 읽지 못했습니다."
            result.raw = "\n\n".join(raw)
            return result

        # 활성 상태 — Android 11+ 는 셸에서 강제로 켜지지 않는 기기가 많다
        enabled = _bluetooth_on(dump.stdout)
        never_enabled = "Bluetooth never enabled" in dump.stdout

        result.add(
            "활성화",
            "켜짐" if enabled else "꺼짐",
            Status.PASS if enabled else Status.WARN,
            ""
            if enabled
            else "셸에서 자동으로 켜지지 않았습니다. 태블릿 화면에 블루투스 사용 "
            "확인창이 떴다면 [허용]을 누르고, 아니면 직접 켠 뒤 다시 검사하세요",
        )

        # MAC 주소 — 한 번도 켜지 않은 기기는 null이 정상이다
        mac = ""
        mac_match = re.search(r"address:\s*([0-9A-Fa-f:]{17})", dump.stdout)
        if mac_match:
            mac = mac_match.group(1).lower()
        if not mac:
            mac = adb.shell(
                serial, "settings get secure bluetooth_address", timeout=10.0
            ).text.lower()
        if mac in ("null", "none"):
            mac = ""

        valid_mac = mac not in INVALID_MACS and len(mac) == 17
        if valid_mac:
            result.add("칩 인식 / MAC", mac.upper(), Status.PASS)
        elif enabled:
            result.add(
                "칩 인식 / MAC",
                "읽기 실패",
                Status.FAIL,
                "블루투스가 켜졌는데도 주소를 못 읽습니다 — BT 모듈 또는 캘리브레이션 데이터 이상",
            )
        else:
            result.add(
                "칩 인식 / MAC",
                "확인 불가 (블루투스 꺼짐)",
                Status.INFO,
                "한 번도 켜지 않은 기기는 주소가 비어 있는 것이 정상입니다",
            )

        # 이름
        name = re.search(r"name:\s*(.+)", dump.stdout)
        if name:
            result.add("기기 이름", name.group(1).strip(), Status.INFO)

        # BLE 지원
        features = adb.shell(serial, "pm list features | grep -i bluetooth", timeout=12.0)
        raw.append(features.stdout)
        if "bluetooth_le" in features.stdout:
            result.add("BLE 지원", "지원", Status.INFO)
        if "feature:android.hardware.bluetooth" in features.stdout:
            result.add("BT 하드웨어 선언", "탑재", Status.PASS)

        # 진단하려고 켠 것이면 원래대로 되돌린다 (svc 가 막힌 빌드에선 무시된다)
        if enabled and not was_on:
            adb.shell(serial, "svc bluetooth disable", timeout=12.0)

        result.raw = "\n\n".join(r for r in raw if r.strip())
        result.status = result.worst()
        if result.status is Status.FAIL:
            result.summary = "블루투스 불량"
            result.advice = (
                "BT/WiFi 콤보 모듈이면 WiFi 결과와 함께 보십시오. "
                "둘 다 불량이면 모듈 전원 또는 32.768kHz 클럭을 우선 확인하세요."
            )
        elif not enabled:
            result.summary = "블루투스가 꺼져 있어 판정 보류"
            result.advice = (
                "태블릿에서 블루투스를 켠 뒤 이 항목을 다시 검사해 주세요.\n"
                "WiFi와 같은 콤보 모듈이라면 WiFi가 정상일 때 BT 하드웨어도 대체로 정상입니다."
            )
        else:
            result.summary = "블루투스 정상"
        return result


class GpsTest(DiagnosticTest):
    id = "radio.gps"
    name = "GPS / 위치"
    category = Category.RADIO
    description = "GPS 하드웨어 인식과 위치 서비스 제공자를 확인합니다."

    def run(self, adb: Adb, serial: str) -> TestResult:
        result = TestResult()
        features = adb.shell(serial, "pm list features | grep -i location", timeout=15.0)
        dump = adb.shell(serial, "dumpsys location", timeout=25.0)
        result.raw = (features.stdout + "\n\n" + dump.stdout).strip()

        has_gps = "location.gps" in features.stdout
        result.add(
            "GPS 하드웨어",
            "탑재" if has_gps else "미탑재",
            Status.PASS if has_gps else Status.INFO,
            "" if has_gps else "WiFi 전용 태블릿은 GPS 미탑재가 정상입니다",
        )

        if not has_gps:
            result.status = Status.INFO
            result.summary = "GPS 미탑재 모델"
            return result

        providers = re.findall(r"^\s*(gps|network|passive|fused)\b", dump.stdout, re.MULTILINE)
        unique = sorted(set(providers))
        result.add(
            "위치 제공자",
            ", ".join(unique) if unique else "없음",
            Status.PASS if "gps" in unique else Status.WARN,
            "" if "gps" in unique else "GPS 제공자가 등록되지 않았습니다",
        )

        result.status = result.worst()
        result.summary = "GPS 정상" if result.status is Status.PASS else "GPS 확인 필요"
        return result
