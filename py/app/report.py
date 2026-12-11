"""진단 결과 리포트 생성 (HTML / JSON)."""

from __future__ import annotations

import html
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .tests import DiagnosticTest, Status, TestResult


def _summarize(results: dict[str, TestResult]) -> dict[str, int]:
    counts = {s.name: 0 for s in Status}
    for result in results.values():
        counts[result.status.name] += 1
    return counts


def is_pass(status: Status) -> bool:
    """항목 통과 여부. 2026-11-19 사용자 결정: 주의(WARN)·오류도 불합격 — 조금이라도 이상하면
    출고하지 않는다. 검사불가(SKIP)는 기기 권한 제한이라 불량 근거가 아니므로 통과."""
    return status in (Status.PASS, Status.INFO, Status.SKIP)


def overall_verdict(results: dict[str, TestResult]) -> tuple[str, str]:
    """전체 판정과 색상을 돌려준다. 하나라도 불합격이면 최종 불합격."""
    if not results:
        return "미검사", Status.SKIP.color
    if all(is_pass(r.status) for r in results.values()):
        return "통과", Status.PASS.color
    return "불합격", Status.FAIL.color


def build_json(
    device_info: dict[str, str],
    tests: dict[str, DiagnosticTest],
    results: dict[str, TestResult],
    note: str = "",
) -> str:
    verdict, _ = overall_verdict(results)
    payload = {
        "생성시각": datetime.now().isoformat(timespec="seconds"),
        "전체판정": verdict,
        "기기정보": device_info,
        "접수메모": note,
        "요약": _summarize(results),
        "항목": [
            {
                "id": test_id,
                "이름": tests[test_id].name if test_id in tests else test_id,
                "분류": tests[test_id].category.value if test_id in tests else "",
                "판정": result.status.korean,
                "요약": result.summary,
                "조치가이드": result.advice,
                "세부": [asdict(f) | {"status": f.status.korean} for f in result.findings],
            }
            for test_id, result in results.items()
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


_CSS = """
* { box-sizing: border-box; }
body { font-family: "Malgun Gothic", "맑은 고딕", system-ui, sans-serif;
       margin: 0; padding: 32px; background: #f5f6f8; color: #1c2530; }
.wrap { max-width: 980px; margin: 0 auto; }
h1 { font-size: 22px; margin: 0 0 4px; }
.sub { color: #64707d; font-size: 13px; margin-bottom: 24px; }
.verdict { display: inline-block; padding: 10px 22px; border-radius: 8px;
           color: #fff; font-size: 20px; font-weight: 700; margin-bottom: 20px; }
.card { background: #fff; border: 1px solid #e2e6ea; border-radius: 10px;
        padding: 18px 20px; margin-bottom: 14px; }
.card h2 { font-size: 15px; margin: 0 0 2px; display: flex;
           align-items: center; gap: 10px; }
.badge { font-size: 11px; font-weight: 700; color: #fff;
         padding: 3px 9px; border-radius: 999px; }
.cat { font-size: 11px; color: #8b95a1; font-weight: 400; }
.summary { font-size: 13px; color: #47535f; margin: 6px 0 10px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid #eef1f4;
         vertical-align: top; }
th { width: 190px; color: #64707d; font-weight: 600; }
td.val { width: 240px; }
td.note { color: #7a8794; font-size: 12px; }
.dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%;
       margin-right: 7px; }
.advice { background: #fff8e6; border-left: 3px solid #d98a00; padding: 10px 14px;
          font-size: 12.5px; margin-top: 12px; border-radius: 0 6px 6px 0;
          white-space: pre-wrap; }
.info-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px 24px;
             font-size: 13px; }
.info-grid div { display: flex; gap: 10px; }
.info-grid b { color: #64707d; font-weight: 600; min-width: 110px; }
.note-box { background: #fff; border: 1px solid #e2e6ea; border-radius: 10px;
            padding: 14px 18px; margin-bottom: 14px; font-size: 13px;
            white-space: pre-wrap; }
footer { text-align: center; color: #9aa4ae; font-size: 11px; margin-top: 28px; }
"""


def build_html(
    device_info: dict[str, str],
    tests: dict[str, DiagnosticTest],
    results: dict[str, TestResult],
    note: str = "",
) -> str:
    verdict, color = overall_verdict(results)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    esc = html.escape

    parts: list[str] = [
        "<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>태블릿 진단 리포트</title>",
        f"<style>{_CSS}</style></head><body><div class='wrap'>",
        "<h1>태블릿 진단 리포트</h1>",
        f"<div class='sub'>생성 시각 {esc(now)}</div>",
        f"<div class='verdict' style='background:{color}'>전체 판정 — {esc(verdict)}</div>",
    ]

    if device_info:
        parts.append("<div class='card'><h2>기기 정보</h2><div class='info-grid'>")
        for key, value in device_info.items():
            parts.append(f"<div><b>{esc(key)}</b><span>{esc(str(value))}</span></div>")
        parts.append("</div></div>")

    if note.strip():
        parts.append(f"<div class='note-box'><b>접수 메모</b><br>{esc(note)}</div>")

    for test_id, result in results.items():
        test = tests.get(test_id)
        name = test.name if test else test_id
        category = test.category.value if test else ""
        parts.append("<div class='card'>")
        parts.append(
            f"<h2><span class='badge' style='background:{result.status.color}'>"
            f"{esc(result.status.korean)}</span>{esc(name)}"
            f"<span class='cat'>{esc(category)}</span></h2>"
        )
        if result.summary:
            parts.append(f"<div class='summary'>{esc(result.summary)}</div>")

        if result.findings:
            parts.append("<table>")
            for finding in result.findings:
                parts.append(
                    "<tr>"
                    f"<th>{esc(finding.label)}</th>"
                    f"<td class='val'><span class='dot' style='background:{finding.status.color}'></span>"
                    f"{esc(finding.value)}</td>"
                    f"<td class='note'>{esc(finding.note)}</td>"
                    "</tr>"
                )
            parts.append("</table>")

        if result.advice:
            parts.append(f"<div class='advice'><b>점검 가이드</b><br>{esc(result.advice)}</div>")
        parts.append("</div>")

    parts.append(
        "<footer>태블릿 진단 프로그램 — ADB 기반 무설치 진단</footer></div></body></html>"
    )
    return "".join(parts)


def save_report(
    path: Path,
    device_info: dict[str, str],
    tests: dict[str, DiagnosticTest],
    results: dict[str, TestResult],
    note: str = "",
) -> Path:
    """확장자에 따라 HTML 또는 JSON으로 저장한다."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        content = build_json(device_info, tests, results, note)
    else:
        content = build_html(device_info, tests, results, note)
    path.write_text(content, encoding="utf-8")
    return path
