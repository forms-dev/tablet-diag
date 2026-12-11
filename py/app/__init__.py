"""태블릿 진단 프로그램.

ADB만으로 안드로이드 태블릿의 하드웨어 상태를 진단한다.
기기에 어떤 앱도 설치하지 않는다.
"""

__version__ = "1.0.0"

# 윈도우 콘솔 기본 코덱(cp949)은 '—' 를 못 찍는다. 진단 출력이 전부 한국어라
# 어느 스크립트든 첫 줄에서 UnicodeEncodeError 로 죽거나, 더 나쁘게는 Qt 콜백
# 안에서 죽어 창이 안 닫힌 채 멈춘다(guitest.py 실측). 패키지를 쓰는 쪽 전부가
# 같은 함정을 밟으므로 여기서 한 번에 막는다.
import sys as _sys

for _stream in (_sys.stdout, _sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")
