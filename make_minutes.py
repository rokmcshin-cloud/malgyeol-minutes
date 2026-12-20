# -*- coding: utf-8 -*-
"""받아쓰기 + 정리(JSON) → 회의록_날짜_제목.docx / .md  (내 컴퓨터에만 저장)

사용:
  python make_minutes.py --transcript <받아쓰기.json> --summary <정리.json> [--outdir content/회의록]
  python make_minutes.py --open-todos            # 지난 회의록의 안 끝난 할 일만 보기
  python make_minutes.py --done <회의록.md> <할일 번호>   # 할 일을 '완료'로 표시(md 안의 표만 바꿈)

정리 JSON 형식 (모든 항목에 녹음 근거 시각 at 필수):
{
  "title": "블로그 운영 회의", "date": "2026-12-18",
  "one_line": "...",
  "key_points": [{"text": "...", "at": "00:12"}],            # 5개 이하
  "decisions":  [{"text": "...", "at": "00:22"}],
  "todos":      [{"owner": "민수", "task": "...", "due": "금요일", "at": "00:39"}],  # 녹음에 없으면 "" → '확인 필요'
  "next_topics":[{"text": "...", "at": "00:53"}],
  "corrections":[{"heard": "민소", "fixed": "민수", "why": "용어집"}]   # 받아쓰기 오인식을 고친 곳(선택)
}
"""
import argparse, json, re, sys
from datetime import date
from pathlib import Path

import os
sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
OUTDIR = Path(os.environ.get("MEETING_OUTDIR", paths.HOME))
NEED = "확인 필요"
TODO_MARK = "<!-- todos:start -->"
TODO_END = "<!-- todos:end -->"


def secs(t: str) -> int:
    p = [int(x) for x in t.strip().split(":")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1]


def safe(name: str) -> str:
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", name).strip("_")[:40] or "회의"


def check(summary: dict, tr: dict) -> list:
    """모든 항목의 근거 시각이 실제 받아쓰기 구간 안에 있는지 확인."""
    errs, segs = [], tr["segments"]
    def has(at):
        try:
            s = secs(at)
        except Exception:
            return False
        return any(seg["start"] - 1 <= s <= seg["end"] + 1 for seg in segs)
    for k in ("one_line", "title", "date"):
        if not summary.get(k):
            errs.append(f"'{k}' 가 비어 있음")
    if len(summary.get("key_points", [])) > 5:
        errs.append("핵심 정리는 5줄 이하")
    for k in ("key_points", "decisions", "todos", "next_topics"):
        for i, it in enumerate(summary.get(k, []), 1):
            if not it.get("at") or not has(it["at"]):
                errs.append(f"{k} {i}번: 녹음 근거 시각(at) '{it.get('at')}' 이 받아쓰기에 없음")
    return errs


def prev_open_todos(exclude: set) -> list:
    """지난 회의록(.md)의 할 일 표에서 상태가 '완료'가 아닌 줄."""
    out = []
    for md in sorted(OUTDIR.glob("회의록_*.md")):
        if md.name in exclude:
            continue
        txt = md.read_text(encoding="utf-8")
        if TODO_MARK not in txt:
            continue
        block = txt.split(TODO_MARK, 1)[1].split(TODO_END, 1)[0]
        for line in block.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 5 and cells[0].isdigit() and cells[4] != "완료":
                out.append({"from": md.stem, "no": cells[0], "owner": cells[1], "task": cells[2],
                            "due": cells[3], "status": cells[4]})
    return out


def build_md(s, tr, carry, fname):
    L = [f"# 회의록 · {s['title']}", "",
         f"- 날짜: {s['date']}", f"- 녹음: {Path(tr['audio']).name} ({tr['duration']}초)",
         f"- 받아쓰기: 내 컴퓨터 faster-whisper ({tr['model']}) · 말한 사람은 구분하지 않음", "",
         "## 한 줄 요약", "", s["one_line"], "", "## 핵심 정리", ""]
    L += [f"- {p['text']} ({p['at']})" for p in s.get("key_points", [])] or ["- 없음"]
    L += ["", "## 결정된 것", ""]
    L += [f"- {d['text']} ({d['at']})" for d in s.get("decisions", [])] or ["- 녹음에서 결정된 것을 찾지 못함"]
    L += ["", "## 할 일", "", TODO_MARK, "| 번호 | 담당 | 할 일 | 마감 | 상태 | 근거 |", "|---|---|---|---|---|---|"]
    for i, t in enumerate(s.get("todos", []), 1):
        L.append(f"| {i} | {t.get('owner') or NEED} | {t['task']} | {t.get('due') or NEED} | 진행 전 | {t['at']} |")
    L += [TODO_END, "", "## 다음 회의 때 다룰 것", ""]
    L += [f"- {n['text']} ({n['at']})" for n in s.get("next_topics", [])] or ["- 없음"]
    if s.get("corrections"):
        L += ["", "## 받아쓰기에서 고친 낱말", ""]
        L += [f"- '{c['heard']}' → '{c['fixed']}' ({c.get('why', '')})" for c in s["corrections"]]
    L += ["", "## 지난 회의에서 아직 안 끝난 할 일", ""]
    L += [f"- [{c['from']}] {c['owner']} · {c['task']} · 마감 {c['due']} · {c['status']}" for c in carry] or ["- 없음"]
    L += ["", "## 받아쓰기 원문", "", "([불분명] = 잘 안 들린 구간, (?) = 확신 낮은 낱말)", ""]
    L += [f"- [{seg['time']}] " + ("[불분명] " if seg["unclear"] else "") + seg["text"] for seg in tr["segments"]]
    return "\n".join(L) + "\n"


def build_docx(s, tr, carry, path):
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    FONT, INK, SUB, ACCENT = "맑은 고딕", RGBColor(0x1F, 0x23, 0x28), RGBColor(0x5B, 0x63, 0x6E), "2F5D50"
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(20)
    sec.top_margin, sec.bottom_margin = Mm(18), Mm(18)

    def font(style, size, bold=False, color=INK):
        st = doc.styles[style]
        st.font.name, st.font.size, st.font.bold, st.font.color.rgb = FONT, Pt(size), bold, color
        st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    font("Normal", 10.5); font("Title", 20, True); font("Heading 1", 13, True, RGBColor(0x2F, 0x5D, 0x50))
    font("List Bullet", 10.5)
    doc.styles["Normal"].paragraph_format.space_after = Pt(4)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.35

    hp = sec.header.paragraphs[0]
    hr = hp.add_run("회의록 자동 정리 · 내 컴퓨터에서 만든 문서"); hr.font.size = Pt(8); hr.font.color.rgb = SUB

    doc.add_paragraph(s["title"], style="Title")
    meta = doc.add_paragraph()
    r = meta.add_run(f"{s['date']}  ·  녹음 {Path(tr['audio']).name} ({tr['duration']}초)  ·  받아쓰기 faster-whisper {tr['model']}")
    r.font.size, r.font.color.rgb = Pt(9), SUB

    def shade(cell, hexcolor):
        tcPr = cell._tc.get_or_add_tcPr(); sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hexcolor); tcPr.append(sh)

    # 한 줄 요약 상자
    box = doc.add_table(rows=1, cols=1); box.alignment = WD_TABLE_ALIGNMENT.CENTER
    c = box.cell(0, 0); shade(c, "EEF4F1"); c.width = Mm(170)
    p = c.paragraphs[0]; rr = p.add_run("한 줄 요약  "); rr.bold = True; rr.font.color.rgb = RGBColor(0x2F, 0x5D, 0x50)
    p.add_run(s["one_line"])

    def bullets(title, items, empty):
        doc.add_paragraph(title, style="Heading 1")
        if not items:
            doc.add_paragraph(empty)
        for it in items:
            bp = doc.add_paragraph(style="List Bullet"); bp.add_run(it["text"])
            t = bp.add_run(f"  {it['at']}"); t.font.size = Pt(8); t.font.color.rgb = SUB

    bullets("핵심 정리", s.get("key_points", []), "없음")
    bullets("결정된 것", s.get("decisions", []), "녹음에서 결정된 것을 찾지 못함")

    def table(title, head, rows, widths):
        doc.add_paragraph(title, style="Heading 1")
        if not rows:
            doc.add_paragraph("없음"); return
        tb = doc.add_table(rows=1, cols=len(head)); tb.style = "Table Grid"
        for i, h in enumerate(head):
            cell = tb.rows[0].cells[i]; shade(cell, ACCENT)
            run = cell.paragraphs[0].add_run(h); run.bold = True; run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        for row in rows:
            cells = tb.add_row().cells
            for i, v in enumerate(row):
                run = cells[i].paragraphs[0].add_run(str(v))
                if v == NEED:
                    run.font.color.rgb = RGBColor(0xB4, 0x3C, 0x2A); run.bold = True
        for row in tb.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Mm(w)

    table("할 일", ["번호", "담당", "할 일", "마감", "근거"],
          [[i, t.get("owner") or NEED, t["task"], t.get("due") or NEED, t["at"]] for i, t in enumerate(s.get("todos", []), 1)],
          [12, 26, 86, 28, 18])
    bullets("다음 회의 때 다룰 것", s.get("next_topics", []), "없음")
    if s.get("corrections"):
        bullets("받아쓰기에서 고친 낱말",
                [{"text": f"'{c['heard']}' → '{c['fixed']}' ({c.get('why', '')})", "at": ""} for c in s["corrections"]], "")
    table("지난 회의에서 아직 안 끝난 할 일", ["회의록", "담당", "할 일", "마감", "상태"],
          [[c["from"].replace("회의록_", ""), c["owner"], c["task"], c["due"], c["status"]] for c in carry],
          [40, 22, 70, 20, 18])

    doc.add_page_break()
    doc.add_paragraph("받아쓰기 원문", style="Heading 1")
    note = doc.add_paragraph("[불분명] = 잘 안 들린 구간, (?) = 확신 낮은 낱말"); note.runs[0].font.color.rgb = SUB
    for seg in tr["segments"]:
        tp = doc.add_paragraph()
        t = tp.add_run(f"{seg['time']}  "); t.font.color.rgb = SUB; t.font.size = Pt(9)
        if seg["unclear"]:
            u = tp.add_run("[불분명] "); u.font.color.rgb = RGBColor(0xB4, 0x3C, 0x2A)
        tp.add_run(seg["text"])
    doc.core_properties.title = f"회의록 {s['title']}"
    doc.save(path)


def free_name(stem: str) -> str:
    """같은 이름이 있으면 덮어쓰지 않고 _2, _3 을 붙인다."""
    n, cand = 1, stem
    while (OUTDIR / f"{cand}.md").exists() or (OUTDIR / f"{cand}.docx").exists():
        n += 1; cand = f"{stem}_{n}"
    return cand


def mark_done(md_path: str, no: str):
    p = Path(md_path)
    txt = p.read_text(encoding="utf-8")
    head, rest = txt.split(TODO_MARK, 1)
    block, tail = rest.split(TODO_END, 1)
    out, hit = [], False
    for line in block.splitlines():
        cells = line.strip().strip("|").split("|")
        if len(cells) >= 6 and cells[0].strip() == str(no):
            cells[4] = " 완료 "; line = "|" + "|".join(cells) + "|"; hit = True
        out.append(line)
    if not hit:
        sys.exit(f"[오류] {no}번 할 일을 찾지 못함")
    p.write_text(head + TODO_MARK + "\n".join(out) + TODO_END + tail, encoding="utf-8")
    print(f"[완료 표시] {p.name} {no}번")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--transcript"); ap.add_argument("--summary")
    ap.add_argument("--open-todos", action="store_true")
    ap.add_argument("--done", nargs=2, metavar=("MD", "NO"))
    a = ap.parse_args()
    if a.done:
        return mark_done(*a.done)
    if a.open_todos:
        for c in prev_open_todos(set()):
            print(f"[{c['from']}] {c['no']}번 {c['owner']} · {c['task']} · 마감 {c['due']} · {c['status']}")
        return
    tr = json.loads(Path(a.transcript).read_text(encoding="utf-8"))
    s = json.loads(Path(a.summary).read_text(encoding="utf-8"))
    errs = check(s, tr)
    if errs:
        print("[중단] 정리 내용이 녹음과 안 맞습니다. 고친 뒤 다시 실행하세요:")
        for e in errs:
            print(" -", e)
        sys.exit(2)
    OUTDIR.mkdir(parents=True, exist_ok=True)
    stem = free_name(f"회의록_{s['date']}_{safe(s['title'])}")
    carry = prev_open_todos({f"{stem}.md"})
    (OUTDIR / f"{stem}.md").write_text(build_md(s, tr, carry, stem), encoding="utf-8")
    build_docx(s, tr, carry, OUTDIR / f"{stem}.docx")
    print(f"[완료] {OUTDIR / (stem + '.docx')}")
    print(f"[완료] {OUTDIR / (stem + '.md')}")
    print(f"       할 일 {len(s.get('todos', []))}개, 지난 회의 미완료 {len(carry)}개")


if __name__ == "__main__":
    main()
