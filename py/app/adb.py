"""ADB 래퍼.

adb.exe 탐색, 기기 목록 조회, 셸 명령 실행, 스트리밍 실행을 담당한다.
Windows에서 콘솔 창이 튀어나오지 않도록 모든 subprocess에 CREATE_NO_WINDOW를 준다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

# Windows에서 자식 프로세스 콘솔 창 숨기기
if sys.platform == "win32":
    _NO_WINDOW = subprocess.CREATE_NO_WINDOW
    _STARTUPINFO = subprocess.STARTUPINFO()
    _STARTUPINFO.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    _STARTUPINFO.wShowWindow = subprocess.SW_HIDE
else:
    _NO_WINDOW = 0
    _STARTUPINFO = None


def _normalize_newlines(text: str) -> str:
    """Windows의 adb는 기기 출력의 LF를 CRLF로 바꿔 내보낸다.

    이 상태로 두면 정규식의 `$` 앵커와 줄 단위 비교가 전부 어긋나므로
    모든 출력을 받는 즉시 LF로 되돌린다.
    """
    if "\r" not in text:
        return text
    return text.replace("\r\n", "\n").replace("\r", "\n")


class AdbNotFound(Exception):
    """adb 실행 파일을 찾지 못했을 때."""


class AdbError(Exception):
    """adb 명령이 실패했을 때."""


class DeviceState(str, Enum):
    DEVICE = "device"            # 정상 연결
    UNAUTHORIZED = "unauthorized"  # USB 디버깅 허용 팝업 대기
    OFFLINE = "offline"
    RECOVERY = "recovery"
    SIDELOAD = "sideload"
    BOOTLOADER = "bootloader"
    UNKNOWN = "unknown"

    @property
    def is_usable(self) -> bool:
        return self is DeviceState.DEVICE


# 사용자에게 보여줄 상태 설명
STATE_MESSAGE = {
    DeviceState.DEVICE: "연결됨",
    DeviceState.UNAUTHORIZED: "USB 디버깅 허용 대기 — 태블릿 화면의 팝업에서 '허용'을 눌러주세요",
    DeviceState.OFFLINE: "오프라인 — 케이블을 다시 연결해 주세요",
    DeviceState.RECOVERY: "리커버리 모드 — 정상 부팅 상태로 전환해 주세요",
    DeviceState.SIDELOAD: "사이드로드 모드 — 정상 부팅 상태로 전환해 주세요",
    DeviceState.BOOTLOADER: "부트로더 모드 — 정상 부팅 상태로 전환해 주세요",
    DeviceState.UNKNOWN: "알 수 없는 상태",
}


@dataclass
class Device:
    serial: str
    state: DeviceState
    model: str = ""
    device: str = ""
    product: str = ""
    transport_id: str = ""

    @property
    def label(self) -> str:
        name = self.model or self.product or self.device
        return f"{name} ({self.serial})" if name else self.serial


@dataclass
class ShellResult:
    """셸 명령 실행 결과. 실패해도 예외 대신 이 객체를 돌려준다."""

    command: str
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    @property
    def text(self) -> str:
        return self.stdout.strip()

    def __bool__(self) -> bool:
        return self.ok


def find_adb() -> str:
    """adb 실행 파일 경로를 찾는다.

    탐색 순서: 환경변수 > PATH > Android SDK 기본 위치 > 프로그램 번들 폴더
    """
    env = os.environ.get("ADB_PATH")
    if env and Path(env).is_file():
        return env

    which = shutil.which("adb")
    if which:
        return which

    candidates: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
    for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(var)
        if root:
            candidates.append(Path(root) / "platform-tools" / "adb.exe")
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        candidates.append(Path(program_files) / "Android" / "platform-tools" / "adb.exe")
    # 프로그램과 함께 배포한 platform-tools
    candidates.append(Path(__file__).resolve().parent.parent / "platform-tools" / "adb.exe")
    candidates.append(Path(sys.argv[0]).resolve().parent / "platform-tools" / "adb.exe")

    for path in candidates:
        if path.is_file():
            return str(path)

    raise AdbNotFound(
        "adb.exe를 찾을 수 없습니다.\n\n"
        "Android SDK Platform-Tools를 설치하거나,\n"
        "프로그램 폴더에 platform-tools 폴더를 함께 두거나,\n"
        "환경변수 ADB_PATH에 adb.exe 경로를 지정해 주세요."
    )


class Adb:
    """adb 명령 실행기."""

    def __init__(self, adb_path: str | None = None) -> None:
        self.adb_path = adb_path or find_adb()

    # ------------------------------------------------------------------ 내부
    def _run(self, args: list[str], timeout: float = 20.0, binary: bool = False):
        cmd = [self.adb_path, *args]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=_NO_WINDOW,
                startupinfo=_STARTUPINFO,
            )
        except subprocess.TimeoutExpired:
            return ShellResult(command=" ".join(args), timed_out=True, returncode=-1)
        except FileNotFoundError as exc:
            raise AdbNotFound(str(exc)) from exc

        if binary:
            # 호출 측에서 raw 바이트가 필요한 경우 stdout을 latin-1로 보존
            stdout = proc.stdout.decode("latin-1")
        else:
            stdout = _normalize_newlines(proc.stdout.decode("utf-8", errors="replace"))
        return ShellResult(
            command=" ".join(args),
            stdout=stdout,
            stderr=_normalize_newlines(proc.stderr.decode("utf-8", errors="replace")),
            returncode=proc.returncode,
        )

    # ------------------------------------------------------------------ 서버
    def start_server(self) -> None:
        self._run(["start-server"], timeout=30.0)

    def kill_server(self) -> None:
        self._run(["kill-server"], timeout=15.0)

    def version(self) -> str:
        res = self._run(["version"], timeout=10.0)
        return res.text

    # ------------------------------------------------------------------ 기기
    def devices(self) -> list[Device]:
        res = self._run(["devices", "-l"], timeout=15.0)
        found: list[Device] = []
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices"):
                continue
            if line.startswith("*"):  # daemon 시작 메시지
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, raw_state = parts[0], parts[1]
            try:
                state = DeviceState(raw_state)
            except ValueError:
                state = DeviceState.UNKNOWN
            dev = Device(serial=serial, state=state)
            for token in parts[2:]:
                if ":" not in token:
                    continue
                key, _, value = token.partition(":")
                if key == "model":
                    dev.model = value.replace("_", " ")
                elif key == "device":
                    dev.device = value
                elif key == "product":
                    dev.product = value
                elif key == "transport_id":
                    dev.transport_id = value
            found.append(dev)
        return found

    def wait_for_device(self, serial: str, timeout: float = 30.0) -> bool:
        res = self._run(["-s", serial, "wait-for-device"], timeout=timeout)
        return res.ok

    # ------------------------------------------------------------------ 셸
    def shell(self, serial: str, command: str, timeout: float = 20.0) -> ShellResult:
        """기기에서 셸 명령을 실행한다."""
        return self._run(["-s", serial, "shell", command], timeout=timeout)

    def shell_binary(self, serial: str, command: str, timeout: float = 30.0) -> bytes:
        """바이너리 출력을 그대로 받는다 (screencap 등)."""
        cmd = [self.adb_path, "-s", serial, "exec-out", command]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=_NO_WINDOW,
                startupinfo=_STARTUPINFO,
            )
        except subprocess.TimeoutExpired:
            return b""
        return proc.stdout

    def getprop(self, serial: str, prop: str = "") -> str:
        return self.shell(serial, f"getprop {prop}".strip()).text

    def getprops(self, serial: str) -> dict[str, str]:
        """전체 시스템 프로퍼티를 dict로 반환."""
        out = self.shell(serial, "getprop", timeout=25.0).stdout
        props: dict[str, str] = {}
        for match in re.finditer(r"^\[([^\]]+)\]: \[(.*)\]$", out, re.MULTILINE):
            props[match.group(1)] = match.group(2)
        return props

    # ------------------------------------------------------------------ 파일
    def push(self, serial: str, local: str, remote: str, timeout: float = 60.0) -> ShellResult:
        return self._run(["-s", serial, "push", local, remote], timeout=timeout)

    def pull(self, serial: str, remote: str, local: str, timeout: float = 60.0) -> ShellResult:
        return self._run(["-s", serial, "pull", remote, local], timeout=timeout)

    # ------------------------------------------------------------------ 스트리밍
    def stream_popen(self, serial: str, command: str) -> subprocess.Popen:
        """getevent, logcat 처럼 계속 출력되는 명령을 위한 Popen 생성.

        newline=None(범용 개행 모드)이므로 CRLF는 파이썬이 알아서 LF로 바꿔준다.
        """
        cmd = [self.adb_path, "-s", serial, "shell", command]
        return subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            bufsize=1,
            universal_newlines=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
            startupinfo=_STARTUPINFO,
        )

    # ------------------------------------------------------------------ 권한
    def has_root(self, serial: str) -> bool:
        res = self.shell(serial, "id", timeout=8.0)
        return "uid=0" in res.stdout

    def read_file(self, serial: str, path: str, timeout: float = 10.0) -> str:
        """기기의 파일을 읽는다. 권한이 없으면 빈 문자열."""
        res = self.shell(serial, f"cat {path} 2>/dev/null", timeout=timeout)
        return res.stdout if res.ok else ""

    def list_dir(self, serial: str, path: str) -> list[str]:
        res = self.shell(serial, f"ls {path} 2>/dev/null")
        if not res.ok:
            return []
        return [line.strip() for line in res.stdout.splitlines() if line.strip()]
