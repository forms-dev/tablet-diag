# 크롬(Pyodide) 안에서 TabletDiag 진단 항목을 그대로 돌리는 연결부.
# 진단 코드는 adb.shell() 을 동기로 부른다. 그 자리에서 WebUSB 결과를 run_sync 로 기다린다(JSPI 필요).
import json
import time

import js
from pyodide.ffi import run_sync

from app.adb import Adb, ShellResult


def _sleep(seconds):
    run_sync(js.sleepMs(int(seconds * 1000)))


time.sleep = _sleep  # 진단 코드의 time.sleep 이 탭을 멈추지 않게


class WebAdb(Adb):
    """app.adb.Adb 와 같은 모양. 셸 명령만 WebUSB 로 보낸다."""

    def __init__(self, dev):
        self.adb_path = "webusb"
        self.dev = dev

    def _run(self, args, timeout=20.0, binary=False):
        # adb 서버 명령(push, pull, wait-for-device 등)은 웹에서 아직 안 한다
        return ShellResult(command=" ".join(args), stderr="웹 버전에서 아직 지원 안 함", returncode=-1)

    def shell(self, serial, command, timeout=20.0):
        r = run_sync(self.dev.shx(command, int(timeout * 1000)))
        return ShellResult(command=command, stdout=r.stdout, stderr=r.stderr,
                           returncode=int(r.exitCode), timed_out=bool(r.timedOut))

    def shell_binary(self, serial, command, timeout=30.0):
        try:
            return bytes(run_sync(self.dev.bytes(command, int(timeout * 1000))).to_py())
        except Exception:
            return b""


class _YieldLock:
    """threading.Lock 대신. 크롬 탭은 스레드가 하나라 진짜 Lock 을 기다리면 탭 전체가 멈춘다.
    여러 대를 동시에 진단할 때 스피커 항목이 한 대씩 돌게 하는 용도라, 기다리는 동안 다른 태블릿에 양보한다."""

    def __init__(self):
        self.held = False

    def __enter__(self):
        while self.held:
            _sleep(0.3)
        self.held = True

    def __exit__(self, *exc):
        self.held = False


import app.tests.interactive as _interactive  # noqa: E402

_interactive.SPEAKER_LOCK = _YieldLock()

# 웹에서 돌리는 항목: 현장 버전 ALL_TESTS 에서 저장소, 시스템 안정성을 빼고(사용자 12/9),
# 배터리 항목을 넣는다(논배터리 모델이면 항목이 스스로 '검사 대상 아님'으로 넘어간다).
SKIP = {"system.storage", "system.runtime"}


def _web_tests():
    from app.tests import ALL_TESTS
    from app.tests.power import BatteryTest
    tests = [t for t in ALL_TESTS if t.id not in SKIP]
    at = next(i for i, t in enumerate(tests) if t.id == "power.usb")
    return tests[:at] + [BatteryTest()] + tests[at:]


WEB_TESTS = {t.id: t for t in _web_tests()}


def list_tests():
    return json.dumps([{"id": t.id, "name": t.name, "category": t.category.value, "description": t.description}
                       for t in WEB_TESTS.values()], ensure_ascii=False)


def item_test(dev, serial):
    """진단 뒤 테스트 모드 Item Test 화면으로 (PC 현장 버전과 같은 동작)."""
    from app.tests.factory import open_item_test
    return bool(open_item_test(WebAdb(dev), serial))


def run_test(dev, serial, test_id):
    from app.report import is_pass
    from app.tests.base import Status
    t = WEB_TESTS[test_id]
    t0 = time.time()
    try:
        r = t.run(WebAdb(dev), serial)
        out = {"status": r.status.value, "summary": r.summary, "advice": r.advice,
               "pass": is_pass(r.status),
               "findings": [{"label": f.label, "value": f.value, "status": f.status.value, "note": f.note}
                            for f in r.findings]}
    except Exception as e:  # 진단 코드가 웹에서 죽는 곳을 찾으려고 그대로 보여 준다
        import traceback
        out = {"status": Status.ERROR.value, "pass": False,
               "summary": f"웹에서 실행 실패: {e!r}", "trace": traceback.format_exc()}
    out.update(id=t.id, name=t.name, sec=round(time.time() - t0, 1))
    return json.dumps(out, ensure_ascii=False)
