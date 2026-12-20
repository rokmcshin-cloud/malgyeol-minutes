# -*- coding: utf-8 -*-
"""회의 기록(JSON) → 회의록_날짜_제목.docx / .md / .txt / .srt  (같은 이름이 있으면 _2 를 붙임, 덮어쓰지 않음)"""
import re
from pathlib import Path

NEED = "확인 필요"
TODO_MARK, TODO_END = "<!-- todos:start -->", "<!-- todos:end -->"


def safe(name):
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", name).strip("_")[:40] or "회의"


def free_stem(outdir: Path, stem: str, ext: str):
    n, cand = 1, stem
    while (outdir / f"{cand}.{ext}").exists():
        n += 1
        cand = f"{stem}_{n}"
    return cand


def names(m):
    return {s["id"]: s["name"] for s in m["speakers"]}


def clock(sec, srt=False):
    ms = int(round(sec * 1000)); h, ms = divmod(ms, 3600000); mi, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{mi:02d}:{s:02d},{ms:03d}" if srt else (f"{h}:{mi:02d}:{s:02d}" if h else f"{mi:02d}:{s:02d}")


def share(m):
    tot = {}
    for l in m["lines"]:
        tot[l["spk"]] = tot.get(l["spk"], 0) + (l["end"] - l["start"])
    all_ = sum(tot.values()) or 1
    return [(s["name"], round(tot.get(s["id"], 0) / all_ * 100)) for s in m["speakers"]]


def auto_note(s):
    if s.get("engine") == "ai":
        return "정리 칸은 내 컴퓨터 안의 AI(Qwen3)가 받아쓰기로 쓴 초안입니다. 항목마다 근거 녹음 시각이 있으니 확인해 주세요."
    return "정리 칸은 녹음 문장을 자동으로 골라 옮긴 초안입니다."


def to_md(m, carry=()):
    nm, s = names(m), m.get("summary", {})
    L = [f"# 회의록 · {m['title']}", "", f"- 날짜: {m['date']}", f"- 길이: {clock(m['duration'])}",
         "- 참석자(발언 비율): " + ", ".join(f"{n} {p}%" for n, p in share(m)),
         f"- 처리: 내 컴퓨터 ({m['engine']['asr']}, 화자 구분 {m['engine']['diarization']})", ""]
    if s.get("auto"):
        L += [f"> {auto_note(s)}", ""]
    L += ["## 한 줄 요약", "", s.get("one_line") or "없음", "", "## 핵심 정리", ""]
    L += [f"- {p['text']} ({p['at']})" for p in s.get("key_points", [])] or ["- 없음"]
    L += ["", "## 결정된 것", ""]
    L += [f"- {d['text']} ({d['at']})" for d in s.get("decisions", [])] or ["- 녹음에서 결정된 것을 찾지 못함"]
    L += ["", "## 할 일", "", TODO_MARK, "| 번호 | 담당 | 할 일 | 마감 | 상태 | 근거 |", "|---|---|---|---|---|---|"]
    for i, t in enumerate(s.get("todos", []), 1):
        L.append(f"| {i} | {t.get('owner') or NEED} | {t['task']} | {t.get('due') or NEED} | {'완료' if t.get('done') else '진행 전'} | {t.get('at', '')} |")
    L += [TODO_END, "", "## 다음 회의 때 다룰 것", ""]
    L += [f"- {n['text']} ({n['at']})" for n in s.get("next_topics", [])] or ["- 없음"]
    for ex in s.get("extra", []):
        L += ["", f"## {ex['title']}", ""] + [f"- {i['text']} ({i['at']})" for i in ex["items"]]
    if m.get("memo"):
        L += ["", "## 메모", "", m["memo"]]
    L += ["", "## 지난 회의에서 아직 안 끝난 할 일", ""]
    L += [f"- [{c['date']} {c['title']}] {c['owner'] or NEED} · {c['task']} · 마감 {c['due'] or NEED}" for c in carry] or ["- 없음"]
    L += ["", "## 받아쓰기", "", "([불분명] 잘 안 들린 구간, (?) 확신 낮은 낱말, ★ 표시한 줄)", ""]
    for l in m["lines"]:
        L.append(f"**{nm[l['spk']]}** {l['time']}{' ★' if l.get('hl') else ''}  ")
        L.append(("[불분명] " if l.get("unclear") else "") + l["text"])
        L.append("")
    return "\n".join(L) + "\n"


def to_txt(m):
    nm = names(m)
    return "\n".join(f"[{l['time']}] {nm[l['spk']]}: {l['text']}" for l in m["lines"]) + "\n"


def to_srt(m):
    nm, out = names(m), []
    for i, l in enumerate(m["lines"], 1):
        out += [str(i), f"{clock(l['start'], True)} --> {clock(l['end'], True)}", f"{nm[l['spk']]}: {l['text']}", ""]
    return "\n".join(out)


def to_docx(m, path, carry=()):
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    FONT = "맑은 고딕"
    INK, SUB, ACC, WARN = RGBColor(0x1F, 0x24, 0x2B), RGBColor(0x5B, 0x63, 0x6E), RGBColor(0x2F, 0x6B, 0x5A), RGBColor(0xB4, 0x3C, 0x2A)
    nm, s = names(m), m.get("summary", {})
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(20)
    sec.top_margin = sec.bottom_margin = Mm(18)

    def style(name, size, bold=False, color=INK):
        st = doc.styles[name]
        st.font.name, st.font.size, st.font.bold, st.font.color.rgb = FONT, Pt(size), bold, color
        st.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), FONT)
    style("Normal", 10.5); style("Title", 20, True); style("Heading 1", 13, True, ACC); style("List Bullet", 10.5)
    doc.styles["Normal"].paragraph_format.space_after = Pt(4)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.35

    def shade(cell, hexcolor):
        pr = cell._tc.get_or_add_tcPr(); sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hexcolor); pr.append(sh)

    def small(p, text, color=SUB, size=9):
        r = p.add_run(text); r.font.size = Pt(size); r.font.color.rgb = color; return r

    doc.add_paragraph(m["title"], style="Title")
    small(doc.add_paragraph(), f"{m['date']}   길이 {clock(m['duration'])}   참석자 " + ", ".join(f"{n} {p}%" for n, p in share(m)))
    if s.get("auto"):
        small(doc.add_paragraph(), auto_note(s), WARN)

    box = doc.add_table(rows=1, cols=1)
    c = box.cell(0, 0); shade(c, "EAF2EE")
    p = c.paragraphs[0]; r = p.add_run("한 줄 요약  "); r.bold = True; r.font.color.rgb = ACC
    p.add_run(s.get("one_line") or "없음")

    def bullets(title, items, empty):
        doc.add_paragraph(title, style="Heading 1")
        if not items:
            doc.add_paragraph(empty)
        for it in items:
            bp = doc.add_paragraph(style="List Bullet"); bp.add_run(it["text"]); small(bp, f"  {it.get('at', '')}", size=8)

    def table(title, head, rows, widths):
        doc.add_paragraph(title, style="Heading 1")
        if not rows:
            doc.add_paragraph("없음"); return
        tb = doc.add_table(rows=1, cols=len(head)); tb.style = "Table Grid"
        for i, h in enumerate(head):
            cell = tb.rows[0].cells[i]; shade(cell, "2F6B5A")
            run = cell.paragraphs[0].add_run(h); run.bold = True; run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        for row in rows:
            cells = tb.add_row().cells
            for i, v in enumerate(row):
                run = cells[i].paragraphs[0].add_run(str(v))
                if v == NEED:
                    run.font.color.rgb = WARN; run.bold = True
        for row in tb.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Mm(w)

    bullets("핵심 정리", s.get("key_points", []), "없음")
    bullets("결정된 것", s.get("decisions", []), "녹음에서 결정된 것을 찾지 못함")
    table("할 일", ["번호", "담당", "할 일", "마감", "상태"],
          [[i, t.get("owner") or NEED, t["task"], t.get("due") or NEED, "완료" if t.get("done") else "진행 전"]
           for i, t in enumerate(s.get("todos", []), 1)], [12, 26, 88, 26, 18])
    bullets("다음 회의 때 다룰 것", s.get("next_topics", []), "없음")
    for ex in s.get("extra", []):
        bullets(ex["title"], ex["items"], "없음")
    if m.get("memo"):
        doc.add_paragraph("메모", style="Heading 1"); doc.add_paragraph(m["memo"])
    table("지난 회의에서 아직 안 끝난 할 일", ["회의", "담당", "할 일", "마감"],
          [[f"{c['date']} {c['title']}", c["owner"] or NEED, c["task"], c["due"] or NEED] for c in carry], [44, 24, 78, 24])

    doc.add_page_break()
    doc.add_paragraph("받아쓰기", style="Heading 1")
    small(doc.add_paragraph(), "[불분명] 잘 안 들린 구간, (?) 확신 낮은 낱말, ★ 표시한 줄")
    colors = {sp["id"]: RGBColor.from_string(sp["color"].lstrip("#")) for sp in m["speakers"]}
    for l in m["lines"]:
        hp = doc.add_paragraph(); hp.paragraph_format.space_after = Pt(0); hp.paragraph_format.keep_with_next = True
        r = hp.add_run(nm[l["spk"]]); r.bold = True; r.font.color.rgb = colors[l["spk"]]
        small(hp, f"  {l['time']}{'  ★' if l.get('hl') else ''}")
        tp = doc.add_paragraph()
        if l.get("unclear"):
            u = tp.add_run("[불분명] "); u.font.color.rgb = WARN
        tp.add_run(l["text"])
    doc.core_properties.title = f"회의록 {m['title']}"
    doc.save(path)


def export(m, outdir: Path, fmt: str, carry=()):
    outdir.mkdir(parents=True, exist_ok=True)
    stem = free_stem(outdir, f"회의록_{m['date']}_{safe(m['title'])}", fmt)
    path = outdir / f"{stem}.{fmt}"
    if fmt == "docx":
        to_docx(m, path, carry)
    else:
        txt = {"md": lambda: to_md(m, carry), "txt": lambda: to_txt(m), "srt": lambda: to_srt(m)}[fmt]()
        path.write_text(txt, encoding="utf-8-sig" if fmt in ("txt", "srt") else "utf-8")
    return path
