# -*- coding: utf-8 -*-
"""말결 회의록: 녹음 → 받아쓰기(faster-whisper) → 화자 구분(sherpa-onnx) → 목소리 기억 맞추기 → 자동 정리 초안.
모두 내 컴퓨터에서만 돈다. 녹음 파일은 읽기만 한다.

명령줄: python pipeline.py <녹음 파일> [--speakers N] [--model small] [--title 제목]
"""
import argparse, json, os, re, sys, time, uuid
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import diarize as D  # noqa: E402
from transcribe import load_audio, MODELS, GLOSSARY, ts  # noqa: E402

import paths  # noqa: E402
HOME = paths.HOME
DATA = HOME / "data"
REC = HOME / "녹음"
VOICES = DATA / "voices.json"
VOICE_MATCH = 0.70   # 목소리 기억과 이 값 이상 닮으면 이름을 붙임 (bench 시험: 23명 중 21명 맞게, 1명 틀리게, 1명 못 붙임)
WORD_UNSURE = 0.5
COLORS = ["#2F6B5A", "#B4552D", "#3C5A99", "#8A6A12", "#7A3F78", "#2E7F8F", "#8F3B3B", "#55606E", "#4E7A2E", "#A0447A"]


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def meeting_path(mid):
    return DATA / f"{mid}.json"


def load_meeting(mid):
    return json.loads(meeting_path(mid).read_text(encoding="utf-8"))


def save_meeting(m):
    DATA.mkdir(parents=True, exist_ok=True)
    m["updated"] = now()
    tmp = meeting_path(m["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(meeting_path(m["id"]))


def list_meetings():
    out = []
    for p in sorted(DATA.glob("m_*.json"), reverse=True):
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        out.append({k: m.get(k) for k in ("id", "title", "date", "duration", "status", "created")} |
                   {"speakers": [s["name"] for s in m.get("speakers", [])],
                    "open_todos": sum(1 for t in m.get("summary", {}).get("todos", []) if not t.get("done"))})
    return out


# ---------- 목소리 기억 ----------
def load_voices():
    if VOICES.exists():
        return json.loads(VOICES.read_text(encoding="utf-8"))
    return {}


def remember_voice(name, vec):
    v = load_voices()
    old = v.get(name)
    vec = np.asarray(vec, dtype=np.float32)
    if old:
        n = old["count"]
        merged = (np.asarray(old["vec"]) * n + vec) / (n + 1)
        merged /= np.linalg.norm(merged) + 1e-9
        v[name] = {"vec": merged.round(5).tolist(), "count": n + 1, "updated": now()}
    else:
        v[name] = {"vec": vec.round(5).tolist(), "count": 1, "updated": now()}
    DATA.mkdir(parents=True, exist_ok=True)
    VOICES.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")


def forget_voice(name):
    v = load_voices()
    v.pop(name, None)
    VOICES.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")


def speaker_vector(samples, lines, spk, limit=60.0):
    """한 화자의 긴 발화부터 최대 limit초를 모아 평균 목소리 특징을 만든다."""
    segs = sorted([(l["end"] - l["start"], l["start"], l["end"]) for l in lines if l["spk"] == spk], reverse=True)
    vecs, used = [], 0.0
    for dur, a, b in segs:
        if dur < 1.0 or used >= limit:
            continue
        vecs.append(D.embed(samples, a, b) * dur)
        used += dur
    if not vecs:
        return None
    v = np.sum(vecs, axis=0)
    return v / (np.linalg.norm(v) + 1e-9)


def match_voices(vectors):
    """vectors: {spk: vec} → {spk: (name, score)}. 한 이름은 한 화자에게만."""
    known = load_voices()
    pairs = []
    for spk, vec in vectors.items():
        if vec is None:
            continue
        for name, item in known.items():
            pairs.append((float(np.dot(vec, np.asarray(item["vec"]))), spk, name))
    pairs.sort(reverse=True)
    out, used_s, used_n = {}, set(), set()
    for score, spk, name in pairs:
        if score < VOICE_MATCH or spk in used_s or name in used_n:
            continue
        out[spk] = (name, round(score, 3))
        used_s.add(spk); used_n.add(name)
    return out


# ---------- 자동 정리 초안 (녹음 문장을 그대로 뽑기만 함, 지어내지 않음) ----------
RE_DECISION = re.compile(r"(결정|확정|하기로|하는 걸로|하는 것으로|로 가죠|로 갑시다|합시다|정하죠|정했|그렇게 하죠|그걸로)")
RE_TODO = re.compile(r"(할게요|하겠습니다|볼게요|보겠습니다|드릴게요|드리겠습니다|부탁|챙겨|정리해서|[아어여해와워겨처려] ?주(?:세요|시고|실래요|십시오|세요요)|주시면 좋겠)")
RE_NEXT = re.compile(r"(다음 ?회의|다음 ?번|다음 ?주에 ?다시|다음에 (?:얘기|논의|다루))")
RE_DUE = re.compile(r"((?:이번|다음) ?주 ?[월화수목금토일]요일|[월화수목금토일]요일|내일|모레|오늘 ?중|이번 ?주|다음 ?주|월말|\d{1,2}월 ?\d{1,2}일|\d{1,2}일)(?:까지|에)?")
RE_NAME = re.compile(r"([가-힣]{2,3}) ?(?:씨|님|대리|과장|팀장|주임|사원|부장|차장|실장)(?:이|가|께서|은|는)?")
STOP = set("그리고 그래서 그럼 그러면 지금 이제 오늘 네 아 음 좀 저희 제가 그거 이거 저거 그건 이건 있는 하는 했는데 하고 해서 합니다 있습니다 같아요 거예요 거 것 수 더 잘 많이 너무 또 다".split())


RE_META = re.compile(r"(시작하겠|시작할게|시작합니다|마치겠|마칠게|여기까지|수고하셨|넘어가겠|넘어갈게|말씀드리겠|들어가겠|정하겠습니다|정하려고)")


def _sentences(lines, names):
    """줄을 문장으로 나누고, 문장마다 첫 낱말의 실제 시각을 붙인다."""
    out = []
    for l in lines:
        words = [] if l.get("edited") else (l.get("words") or [])
        if words:
            buf, start = "", None
            for w in words:
                if start is None:
                    start = w[0]
                buf += w[2]
                if re.search(r"[.?!]$", w[2].strip()):
                    if len(buf.strip()) >= 4:
                        out.append({"text": buf.strip(), "at": ts(start), "spk": names.get(l["spk"], "")})
                    buf, start = "", None
            if len(buf.strip()) >= 4:
                out.append({"text": buf.strip(), "at": ts(start), "spk": names.get(l["spk"], "")})
            continue
        for s in re.split(r"(?<=[.?!])\s+", l["text"]):
            s = s.strip()
            if len(s) >= 4:
                out.append({"text": s, "at": ts(l["start"]), "spk": names.get(l["spk"], "")})
    return out


def auto_summary(m):
    names = {s["id"]: s["name"] for s in m["speakers"]}
    sents = _sentences(m["lines"], names)
    clean = lambda t: re.sub(r"\(\?\)|\[불분명\]\s*", "", t).strip()
    decisions = [{"text": clean(s["text"]), "at": s["at"]} for s in sents if RE_DECISION.search(s["text"]) and not RE_META.search(s["text"])]
    todos = []
    for s in sents:
        if not RE_TODO.search(s["text"]) or RE_META.search(s["text"]):
            continue
        t = clean(s["text"])
        owner = ""
        mm = RE_NAME.search(t)
        if mm:
            owner = mm.group(1)
        elif re.search(r"(제가|저는|제 쪽에서)", t) or re.search(r"(할게요|하겠습니다|볼게요|보겠습니다|드릴게요|드리겠습니다)", t):
            owner = s["spk"]  # 스스로 하겠다고 한 말은 말한 사람이 담당 ('참석자 2'면 이름을 붙인 뒤 다시 뽑기)
        due = RE_DUE.search(t)
        todos.append({"owner": owner, "task": t, "due": due.group(0) if due else "", "at": s["at"], "done": False})
    nexts = [{"text": clean(s["text"]), "at": s["at"]} for s in sents if RE_NEXT.search(s["text"])]
    # 핵심 문장: 자주 나온 낱말을 많이 담은 문장 (순서는 녹음 순서)
    freq = {}
    for s in sents:
        for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", s["text"]):
            if w not in STOP:
                freq[w] = freq.get(w, 0) + 1
    scored = []
    for i, s in enumerate(sents):
        ws = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", s["text"]) if w not in STOP]
        if len(ws) < 3:
            continue
        scored.append((sum(freq[w] for w in set(ws)) / (len(ws) ** 0.5), i))
    top = sorted(i for _, i in sorted(scored, reverse=True)[:5])
    key = [{"text": clean(sents[i]["text"]), "at": sents[i]["at"]} for i in top]
    one = decisions[0]["text"] if decisions else (key[0]["text"] if key else "")
    return {"one_line": one, "key_points": key, "decisions": decisions[:8], "todos": todos[:12],
            "next_topics": nexts[:6], "auto": True,
            "note": "자동 초안: 녹음 문장을 규칙으로 골라 옮긴 것. 고쳐서 쓰세요."}


# ---------- 처리 ----------
def process(audio_path, num_speakers=None, model="small", title=None, progress=lambda p, msg: None, mid=None):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from faster_whisper import WhisperModel
    audio_path = Path(audio_path)
    mid = mid or "m_" + datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]
    t0 = time.time()
    progress(0.02, "소리 읽는 중")
    x = load_audio(audio_path)
    dur = len(x) / 16000
    progress(0.05, "받아쓰기 모델 여는 중")
    mpath = MODELS / model
    if not (mpath / "model.bin").exists():  # 정확 모델이 없으면 빠른 모델로
        model, mpath = "small", MODELS / "small"
    wm = WhisperModel(str(mpath), device="cpu", compute_type="int8")
    words_hint = []
    if GLOSSARY.exists():
        words_hint = [w.strip() for w in GLOSSARY.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]
    prompt = ("회의 녹음. 자주 나오는 말: " + ", ".join(words_hint) + ".") if words_hint else None
    segs, info = wm.transcribe(x, language="ko", beam_size=5, condition_on_previous_text=False,
                               word_timestamps=True, initial_prompt=prompt)
    words = []
    for s in segs:
        unclear = s.avg_logprob < -1.0 or (s.no_speech_prob > 0.6 and s.avg_logprob < -0.7)
        for w in (s.words or []):
            words.append({"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word,
                          "prob": round(w.probability, 3), "unclear": unclear})
        progress(0.05 + 0.7 * min(1.0, s.end / max(dur, 1)), "받아쓰는 중")
    progress(0.78, "목소리 나누는 중")
    dsegs = D.diarize_own(x, num_speakers=num_speakers, progress=lambda f: progress(0.78 + 0.15 * f, "목소리 나누는 중"))
    raw_lines = D.assign_words(dsegs, words)
    lines = []
    for i, l in enumerate(raw_lines):
        text = "".join(w["word"] + ("(?)" if w["prob"] < WORD_UNSURE else "") for w in l["words"]).strip()
        unclear = sum(1 for w in l["words"] if w["unclear"]) > len(l["words"]) / 2
        lines.append({"id": f"l{i}", "spk": l["spk"], "start": round(l["start"], 2), "end": round(l["end"], 2),
                      "time": ts(l["start"]), "text": text, "unclear": unclear, "hl": False,
                      "words": [[w["start"], w["end"], w["word"], w["prob"]] for w in l["words"]]})
    spk_ids = sorted({l["spk"] for l in lines})
    progress(0.94, "목소리 기억과 맞춰 보는 중")
    vecs = {s: speaker_vector(x, lines, s) for s in spk_ids}
    matched = match_voices(vecs)
    speakers = []
    for k, s in enumerate(spk_ids):
        name, score = matched.get(s, (f"참석자 {k + 1}", None))
        speakers.append({"id": s, "name": name, "color": COLORS[k % len(COLORS)], "matched": score,
                         "vec": None if vecs[s] is None else vecs[s].round(5).tolist()})
    stem = audio_path.stem
    date = re.match(r"(\d{4}-\d{2}-\d{2})", stem)
    m = {"id": mid, "title": title or re.sub(r"^\d{4}-\d{2}-\d{2}[_ ]?", "", stem) or "회의",
         "date": date.group(1) if date else datetime.fromtimestamp(audio_path.stat().st_mtime).strftime("%Y-%m-%d"),
         "audio": str(audio_path), "duration": round(dur, 1), "created": now(), "status": "done",
         "engine": {"asr": f"faster-whisper {model}", "diarization": f"silero VAD + {D.DEFAULT_EMB} 스펙트럴 묶기",
                    "num_speakers": num_speakers or "자동", "elapsed_sec": round(time.time() - t0, 1)},
         "speakers": speakers, "lines": lines, "memo": ""}
    m["summary"] = auto_summary(m)
    save_meeting(m)
    progress(1.0, "끝")
    return m


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--speakers", type=int, default=None)
    ap.add_argument("--model", default="small")
    ap.add_argument("--title")
    a = ap.parse_args()
    m = process(a.audio, a.speakers, a.model, a.title, progress=lambda p, msg: print(f"\r{int(p*100):3d}% {msg}   ", end="", flush=True))
    print(f"\n[완료] {meeting_path(m['id'])}  화자 {len(m['speakers'])}명, 줄 {len(m['lines'])}개, {m['engine']['elapsed_sec']}초")
    for l in m["lines"][:40]:
        nm = next(s["name"] for s in m["speakers"] if s["id"] == l["spk"])
        print(f"[{l['time']}] {nm}: {l['text']}")
