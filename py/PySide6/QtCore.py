# 크롬(Pyodide)용 빈 자리. app/input_stream.py 가 PC 화면용 QThread 를 import 하지만
# 웹 진단은 그 안의 probe_input_devices() 만 쓴다. 실시간 스트림 스레드는 웹에서 안 돈다.
class QThread:
    def __init__(self, *a, **k):
        raise RuntimeError("웹 버전에는 PC 화면 스레드가 없습니다")


def Signal(*a, **k):
    return None
