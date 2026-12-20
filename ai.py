# -*- coding: utf-8 -*-
"""말결 AI: 내 컴퓨터 안에서만 도는 작은 언어 모델(llama.cpp + Qwen3 4B)로
노션 AI 회의록처럼 '요약 쓰기'와 '회의에 물어보기'를 한다. 인터넷으로 아무것도 보내지 않는다.

지어내기 막기:
- 모델에게 받아쓰기 줄마다 [mm:ss] 시각을 주고, 모든 항목에 근거 시각을 달게 한다.
- 돌아온 시각이 실제 줄에 없으면 그 항목은 버린다(validate). 담당자는 참석자 이름이나 받아쓰기에 나온 이름만.
"""
import json, os, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

CHUNK_CHARS = 4500     # 한 번에 모델에 넣는 받아쓰기 글자 수 (약 4천 토큰)
CTX = 8192
RE_DUE = re.compile(r"((?:이번|다음) ?주 ?[월화수목금토일]요일|[월화수목금토일]요일|내일|모레|오늘 ?중|이번 ?주|다음 ?주|월말|\d{1,2}월 ?\d{1,2}일|\d{1,2}일)(?:까지)?")
EMPTY = {"", "없음", "미정", "확인 필요", "모름", "알 수 없음", "n/a", "none", "null", "-"}

TEMPLATES = {
    "basic": {"label": "기본 회의", "focus": "회의 전체", "extra": []},
    "weekly": {"label": "정기·주간 회의", "focus": "지난주 진행 상황, 이번 주 계획, 막힌 점", "extra": ["진행 상황", "막힌 점"]},
    "one_on_one": {"label": "1:1 면담", "focus": "상대의 고민과 요청, 피드백, 합의한 것", "extra": ["고민·요청", "피드백"]},
    "client": {"label": "고객·거래처 미팅", "focus": "고객 요청, 우려 사항, 조건·숫자, 다음 단계", "extra": ["고객 요청", "우려 사항"]},
    "brainstorm": {"label": "아이디어 회의", "focus": "나온 아이디어와 장단점, 골라진 것", "extra": ["나온 아이디어"]},
    "interview": {"label": "면접·인터뷰", "focus": "질문과 답, 강점, 확인할 점", "extra": ["주요 답변", "확인할 점"]},
}

ITEM = {"type": "object", "properties": {"text": {"type": "string"}, "at": {"type": "string"}}, "required": ["text", "at"]}
TODO = {"type": "object", "properties": {"task": {"type": "string"}, "owner": {"type": "string"},
                                         "due": {"type": "string"}, "at": {"type": "string"}},
        "required": ["task", "owner", "due", "at"]}


def schema(extra):
    props = {"one_line": {"type": "string"}, "key_points": {"type": "array", "items": ITEM},
             "decisions": {"type": "array", "items": ITEM}, "todos": {"type": "array", "items": TODO},
             "next_topics": {"type": "array", "items": ITEM}}
    for i, _ in enumerate(extra):
        props[f"extra{i}"] = {"type": "array", "items": ITEM}
    return {"type": "object", "properties": props, "required": list(props)}


# ---------- 모델 찾기·실행 ----------
def llama_exe():
    for p in (paths.TOOLS / "llama" / "bin" / "llama-completion.exe", paths.HERE / "llama" / "llama-completion.exe"):
        if p.exists():
            return p
    return None


def model_file():
    cands = [paths.TOOLS / "llm"]
    if paths.IN_ASIDE:
        cands.append(Path(r"G:\AsideWorkspace\models"))
    for d in cands:
        try:
            for f in sorted(d.glob("*.gguf")):
                if f.stat().st_size > 500_000_000:
                    return f
        except OSError:
            pass
    return None


def available():
    return bool(llama_exe() and model_file())


def run(system, user, json_schema=None, n_predict=1200, temp=0.2, timeout=1800):
    exe, model = llama_exe(), model_file()
    if not (exe and model):
        raise RuntimeError("AI 모델이 아직 없어요. 설정에서 'AI 요약' 모델을 내려받아 주세요.")
    td = paths.HOME / "data" / "_ai"; td.mkdir(parents=True, exist_ok=True)
    tag = f"{os.getpid()}_{time.time_ns()}"
    pf, sf, jf = td / f"{tag}_p.txt", td / f"{tag}_s.txt", td / f"{tag}_j.json"
    # Qwen 대화 형식(ChatML)을 직접 만들어 넣는다 (-no-cnv 에서는 -sys 가 적용되지 않음)
    chat = f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"
    try:
        pf.write_text(chat, encoding="utf-8")
        cmd = [str(exe), "-m", str(model), "-f", str(pf), "-n", str(n_predict),
               "--temp", str(temp), "-c", str(CTX), "--no-display-prompt", "-no-cnv", "--no-warmup"]
        if json_schema:
            jf.write_text(json.dumps(json_schema, ensure_ascii=False), encoding="utf-8")
            cmd += ["-jf", str(jf)]
        flags = 0x08000000 if os.name == "nt" else 0  # 검은 창 안 띄움
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
    finally:
        for f in (pf, sf, jf):
            try:
                f.unlink()
            except OSError:
                pass
    out = r.stdout.decode("utf-8", "replace").replace("[end of text]", "").replace("<|im_end|>", "").strip()
    if r.returncode != 0 and not out:
        raise RuntimeError("AI 실행 실패: " + r.stderr.decode("utf-8", "replace")[-300:])
    return out


def parse_json(s):
    s = s[s.find("{"): s.rfind("}") + 1]
    return json.loads(s)


# ---------- 받아쓰기 → 글 ----------
def sec(at):
    try:
        parts = [int(x) for x in str(at).strip().split(":")]
    except ValueError:
        return None
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return None


def lines_text(m):
    nm = {s["id"]: s["name"] for s in m["speakers"]}
    return [f"[{l['time']}] {nm.get(l['spk'], '?')}: {l['text']}" for l in m["lines"]]


def chunks(rows, size=CHUNK_CHARS):
    out, cur, n = [], [], 0
    for r in rows:
        if cur and n + len(r) > size:
            out.append(cur); cur, n = [], 0
        cur.append(r); n += len(r) + 1
    if cur:
        out.append(cur)
    return out


SYS_SUM = ("너는 회의록을 정리하는 비서다. 받아쓰기에 실제로 나온 내용만 한국어로 짧게 정리한다. "
           "없는 사실·숫자·이름·날짜를 지어내지 않는다. 모든 항목의 at 에는 근거가 된 줄의 [mm:ss] 시각을 그대로 적는다. "
           "담당(owner)·마감(due)이 받아쓰기에 없으면 빈 문자열로 둔다. '제가 할게요'처럼 스스로 맡겠다고 한 일은 말한 사람이 담당이다. "
           "인사·진행 멘트(시작하겠습니다, 수고하셨습니다)는 넣지 않는다. 한 줄 요약은 회의 결과를 한 문장으로 쓴다.")


def _prompt(m, rows, tpl, part=None):
    t = TEMPLATES.get(tpl, TEMPLATES["basic"])
    extra = "".join(f"\n- extra{i}: '{name}' 항목" for i, name in enumerate(t["extra"]))
    head = (f"회의 제목: {m.get('title', '')}\n회의 종류: {t['label']} (특히 볼 것: {t['focus']})\n"
            f"참석자: {', '.join(s['name'] for s in m['speakers'])}\n"
            f"칸 설명: key_points=핵심 정리(5개 이하), decisions=결정된 것, todos=할 일, next_topics=다음 회의 때 다룰 것{extra}\n")
    if m.get("memo"):
        head += f"\n참석자가 직접 쓴 메모(중요하게 반영, 시각은 받아쓰기에서 찾아 달기):\n{m['memo'][:1500]}\n"
    if part:
        head += f"\n(긴 회의의 {part[0]}/{part[1]} 부분)\n"
    return head + "\n받아쓰기:\n" + "\n".join(rows)


def validate(s, m, extra_names=()):
    """근거 시각이 실제 줄에 없는 항목은 버리고, 시각을 그 줄의 시각으로 맞춘다."""
    names = {sp["name"] for sp in m["speakers"]}
    alltext = " ".join(l["text"] for l in m["lines"])
    grams = [(_bigrams(l["text"]), l) for l in m["lines"]]

    def snap(at, text):
        """항목 내용과 가장 많이 겹치는 줄을 찾아 그 줄 시각을 단다(모델이 적은 시각 근처를 조금 더 쳐 줌).
        어느 줄과도 거의 안 겹치면 근거 없는 항목으로 보고 버린다."""
        q = _bigrams(text)
        if not q:
            return None
        t = sec(at)
        best = (0.0, None)
        for g, l in grams:
            sc = len(q & g) / len(q)
            if t is not None and l["start"] - 3 <= t <= l["end"] + 3:
                sc += 0.15
            if sc > best[0]:
                best = (sc, l["time"])
        return best[1] if best[0] >= 0.3 else None

    def items(lst, cap):
        out, seen = [], set()
        for it in lst or []:
            text = str(it.get("text", "")).strip()
            at = snap(it.get("at"), text)
            if not text or not at or text in seen:
                continue
            seen.add(text); out.append({"text": text[:300], "at": at})
        return out[:cap]

    todos = []
    for t in s.get("todos") or []:
        task = str(t.get("task", "")).strip(); at = snap(t.get("at"), task)
        if not at or not task:
            continue
        src = " ".join(l["text"] for l in m["lines"] if l["time"] == at)
        owner = str(t.get("owner", "")).strip()
        owner = "" if owner.lower() in EMPTY else owner
        if owner and owner not in names and owner not in alltext:
            owner = ""  # 받아쓰기에 없는 이름은 쓰지 않음
        due = str(t.get("due", "")).strip()
        due = "" if due.lower() in EMPTY else due
        if due and due.replace("까지", "").strip() not in alltext:  # 녹음에 없는 날짜는 쓰지 않고, 그 줄에서 다시 찾음
            mm = RE_DUE.search(src)
            due = mm.group(0) if mm else ""
        todos.append({"owner": owner, "task": task[:300], "due": due[:40], "at": at, "done": False})
    one = str(s.get("one_line", "")).strip()
    out = {"one_line": one[:300], "key_points": items(s.get("key_points"), 5), "decisions": items(s.get("decisions"), 8),
           "todos": todos[:15], "next_topics": items(s.get("next_topics"), 6), "auto": True, "engine": "ai"}
    out["extra"] = [{"title": name, "items": items(s.get(f"extra{i}"), 8)} for i, name in enumerate(extra_names)]
    seen = {i["text"] for i in out["key_points"]} | {i["text"] for i in out["decisions"]}
    for e in out["extra"]:  # 핵심 정리와 똑같은 문장은 빼서 같은 말이 두 번 나오지 않게
        e["items"] = [i for i in e["items"] if i["text"] not in seen and not any(_overlap(i["text"], s) > 0.8 for s in seen)]
    out["extra"] = [e for e in out["extra"] if e["items"]]
    return out


def _overlap(a, b):
    A, B = _bigrams(a), _bigrams(b)
    return len(A & B) / (min(len(A), len(B)) or 1)


def summarize(m, tpl="basic", progress=lambda p, msg: None):
    t = TEMPLATES.get(tpl, TEMPLATES["basic"])
    sch = schema(t["extra"])
    parts = chunks(lines_text(m))
    if not parts:
        raise RuntimeError("받아쓰기가 비어 있어요")
    got = []
    for i, rows in enumerate(parts):
        progress(i / (len(parts) + (1 if len(parts) > 1 else 0)), f"AI가 요약 쓰는 중 ({i + 1}/{len(parts)})")
        raw = run(SYS_SUM, _prompt(m, rows, tpl, (i + 1, len(parts)) if len(parts) > 1 else None), sch)
        try:
            got.append(parse_json(raw))
        except ValueError:
            continue
    if not got:
        raise RuntimeError("AI 답을 읽지 못했어요. 다시 시도해 주세요.")
    if len(got) == 1:
        merged = got[0]
    else:  # 부분 요약을 모아 한 번 더 정리
        progress(len(parts) / (len(parts) + 1), "AI가 부분 요약을 합치는 중")
        bag = {k: [] for k in sch["properties"] if k != "one_line"}
        for g in got:
            for k in bag:
                bag[k] += g.get(k) or []
        user = ("아래는 긴 회의를 나눠 뽑은 항목들이다. 겹치는 것은 하나로 합치고, 중요한 것만 남겨 같은 형식으로 다시 써라. "
                "각 항목의 at 은 바꾸지 말고 그대로 둔다. 한 줄 요약은 회의 전체 결과로 새로 쓴다.\n"
                f"회의 제목: {m.get('title', '')}\n부분 한 줄 요약: " + " / ".join(g.get("one_line", "") for g in got) +
                "\n항목(JSON):\n" + json.dumps(bag, ensure_ascii=False)[:9000])
        try:
            merged = parse_json(run(SYS_SUM, user, sch, n_predict=1500))
        except (ValueError, RuntimeError):
            merged = {"one_line": got[0].get("one_line", ""), **bag}
    out = validate(merged, m, t["extra"])
    out["template"] = tpl
    out["made"] = time.strftime("%Y-%m-%d %H:%M")
    progress(1.0, "끝")
    return out


# ---------- 물어보기 ----------
def _bigrams(s):
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def retrieve(rows, question, limit=CHUNK_CHARS):
    """질문과 겹치는 낱말이 많은 줄(앞뒤 한 줄 포함)을 골라 시간 순서로 돌려준다."""
    if sum(len(r) for r in rows) <= limit:
        return rows
    q = _bigrams(question)
    score = [(len(q & _bigrams(r)), i) for i, r in enumerate(rows)]
    keep, n = set(), 0
    for sc, i in sorted(score, reverse=True):
        if sc == 0 and keep:
            break
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(rows) and j not in keep:
                keep.add(j); n += len(rows[j])
        if n > limit:
            break
    return [rows[i] for i in sorted(keep)]


SYS_ASK = ("너는 회의 기록을 보고 질문에 답하는 비서다. 아래 받아쓰기에 있는 내용만으로 한국어로 짧고 정확하게 답한다. "
           "답의 근거가 된 줄의 시각을 [mm:ss] 형태로 문장 끝에 붙인다. 받아쓰기에 답이 없으면 '회의에서 나오지 않았어요'라고만 답한다. "
           "추측하거나 지어내지 않는다.")


def ask(meetings, question):
    """meetings: 회의 1개 또는 여러 개. 답과 근거(실제로 있는 시각만)를 돌려준다."""
    question = question.strip()[:500]
    if not question:
        raise RuntimeError("질문을 적어 주세요")
    multi = len(meetings) > 1
    rows, index = [], {}
    for m in meetings:
        tag = f"{m['date']} {m['title']}"
        for r, l in zip(lines_text(m), m["lines"]):
            label = f"[{tag} {l['time']}]" if multi else f"[{l['time']}]"
            rows.append(label + r[r.index("]") + 1:])
            index[label] = {"meeting": m["id"], "title": m["title"], "date": m["date"], "at": l["time"], "start": l["start"], "text": l["text"]}
    ctx = retrieve(rows, question)
    sys_p = SYS_ASK.replace("[mm:ss]", "[날짜 제목 mm:ss]") if multi else SYS_ASK
    ans = run(sys_p, "받아쓰기:\n" + "\n".join(ctx) + f"\n\n질문: {question}", None, n_predict=500, temp=0.2)
    ans = ans.strip()
    cites, seen = [], set()
    for c in re.findall(r"\[[^\[\]]{4,80}\]", ans):
        if c in index and c not in seen:
            seen.add(c); cites.append(index[c])
        elif c not in index:
            ans = ans.replace(c, "")  # 없는 시각은 지움
    return {"answer": re.sub(r"\s{2,}", " ", ans).strip(), "cites": cites}
