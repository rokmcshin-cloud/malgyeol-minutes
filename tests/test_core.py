# -*- coding: utf-8 -*-
"""핵심 규칙 시험 (python tests\\test_core.py). 녹음 없이 돌아간다."""
import sys, tempfile, os
from pathlib import Path
import shutil
_T = Path(__file__).parent / "_tmp"
shutil.rmtree(_T, ignore_errors=True); _T.mkdir()
os.environ["MALGYEOL_HOME"] = str(_T)
sys.path.insert(0, str(Path(__file__).parent.parent))
import pipeline as P  # noqa: E402
import diarize as D  # noqa: E402
import export as E  # noqa: E402

def line(i, spk, t, text):
    return {"id": f"l{i}", "spk": spk, "start": t, "end": t + 3, "time": P.ts(t), "text": text, "words": [], "unclear": False}

m = {"id": "m_test", "title": "시험 회의", "date": "2026-12-18", "duration": 60, "audio": "x.mp3", "memo": "",
     "engine": {"asr": "t", "diarization": "t", "elapsed_sec": 1},
     "speakers": [{"id": 0, "name": "김 팀장", "color": "#2F6B5A"}, {"id": 1, "name": "참석자 2", "color": "#B4552D"}],
     "lines": [line(0, 0, 0, "자, 시작할게요. 오늘은 두 가지 정하겠습니다."),
               line(1, 1, 4, "원가표는 제가 이번 주 금요일까지 정리해서 공유 드릴게요."),
               line(2, 0, 8, "좋아요. 출시는 1월 둘째 주로 하는 걸로 결정하죠."),
               line(3, 0, 12, "현우 씨가 촬영 일정 잡아주세요."),
               line(4, 1, 16, "다음 회의 때는 리뷰 대응을 얘기했으면 좋겠어요."),
               line(5, 0, 20, "오늘은 여기까지 하겠습니다. 수고하셨어요.")]}
s = P.auto_summary(m)
fails = 0
def check(name, ok):
    global fails
    print(("통과 " if ok else "실패 ") + name)
    fails += 0 if ok else 1

tasks = [t["task"] for t in s["todos"]]
check("인사·진행 멘트는 할 일이 아님", not any("시작할게요" in t or "여기까지" in t for t in tasks))
check("'제가 ~드릴게요'는 말한 사람이 담당", any(t["owner"] == "참석자 2" and "원가표" in t["task"] for t in s["todos"]))
check("마감 '이번 주 금요일' 찾기", any("금요일" in t["due"] for t in s["todos"]))
check("'○○ 씨가 ~주세요'는 그 사람이 담당", any(t["owner"] == "현우" for t in s["todos"]))
check("결정 찾기", any("1월 둘째 주" in d["text"] for d in s["decisions"]))
check("진행 멘트는 결정이 아님", not any("정하겠습니다" in d["text"] for d in s["decisions"]))
check("다음 회의 안건 찾기", any("리뷰" in n["text"] for n in s["next_topics"]))
check("모든 항목에 녹음 시각", all(it.get("at") for k in ("key_points", "decisions", "todos", "next_topics") for it in s[k]))

# 화자 붙이기: 짧게 튀는 화자는 메우고, 바뀌는 곳에서 줄을 나눔
segs = [(0, 3, 0), (3, 3.3, 1), (3.3, 6, 0), (6.5, 9, 1)]
words = [{"start": a, "end": a + 0.4, "word": f" w{i}", "prob": .9, "unclear": False} for i, a in enumerate([0.2, 1, 2, 3.05, 4, 5, 6.6, 7.5, 8.4])]
lines = D.assign_words(segs, words)
check("짧게 튄 화자는 메움", [l["spk"] for l in lines] == [0, 1])
check("줄 나누기 낱말 수", [len(l["words"]) for l in lines] == [6, 3])

# 내보내기: 같은 이름이면 덮어쓰지 않음
m["summary"] = s
out = Path(os.environ["MALGYEOL_HOME"])
a = E.export(m, out, "md"); b = E.export(m, out, "md"); c = E.export(m, out, "docx"); d = E.export(m, out, "srt")
check("같은 이름이면 _2", a != b and b.stem.endswith("_2"))
check("docx 만들어짐", c.exists() and c.stat().st_size > 5000)
check("srt 시간 형식", "00:00:00,000 --> 00:00:03,000" in d.read_text(encoding="utf-8-sig"))
check("md 에 확인 필요 표시", "확인 필요" in a.read_text(encoding="utf-8") or all(t["owner"] and t["due"] for t in s["todos"]))
# 폴더 위치: 망고 님 컴퓨터가 아니면 모델은 프로그램 폴더 안 models 에
import paths  # noqa: E402
if os.environ.get("MALGYEOL_MODELS"):
    check("모델 폴더 환경변수 따름", str(paths.TOOLS) == os.environ["MALGYEOL_MODELS"])
elif paths.IN_ASIDE:
    check("Aside 안: 모델은 tools 폴더", paths.SPK.parent.name == "tools")
else:
    check("배포판: 모델은 프로그램 폴더 안 models", paths.SPK.parent == paths.HERE / "models" and paths.FW.parent == paths.HERE / "models")
import transcribe as T  # noqa: E402
check("받아쓰기·회의 폴더가 같은 곳", T.INBOX.parent == P.HOME and T.MODELS == paths.FW)

# AI 요약 검사 (모델 없이 규칙만): 녹음에 없는 말·사람·날짜는 빠짐
import ai  # noqa: E402
raw = {"one_line": "출시일 결정", "key_points": [{"text": "출시는 1월 둘째 주로 결정", "at": "00:30"}],
       "decisions": [{"text": "화성 이주 계획 발표", "at": "00:02"}],
       "todos": [{"owner": "참석자 2", "task": "원가표 정리해서 공유", "due": "2025-04-05", "at": "00:00"},
                 {"owner": "철수", "task": "현우 씨 촬영 일정 잡기", "due": "", "at": "00:12"}],
       "next_topics": [], "extra0": [{"text": "출시는 1월 둘째 주로 결정", "at": "00:08"}]}
v = ai.validate(raw, m, ["진행 상황"])
check("AI: 시각을 실제 줄로 맞춤", v["key_points"] and v["key_points"][0]["at"] == "00:08")
check("AI: 녹음에 없는 결정은 뺌", not v["decisions"])
check("AI: 녹음에 없는 마감은 녹음 속 말로 바꿈", v["todos"][0]["due"] != "2025-04-05")
check("AI: 녹음에 없는 담당은 비움", all(t["owner"] != "철수" for t in v["todos"]))
check("AI: 핵심 정리와 같은 칸 내용은 뺌", not v["extra"])
check("AI: 회의 종류 6개", len(ai.TEMPLATES) == 6 and all("label" in t for t in ai.TEMPLATES.values()))

# PyAV 없이도 돌아감: av 가 없으면 빈 모듈로 대신하고, FFmpeg 가 없으면 wav 는 직접 읽음
import wave, numpy as np  # noqa: E402
import transcribe as T2  # noqa: E402
wp = _T / "t.wav"
with wave.open(str(wp), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes((np.sin(np.arange(48000) / 10) * 8000).astype("<i2").repeat(2).tobytes())
check("wav 직접 읽기 16kHz 모노", abs(len(T2._read_wav(wp)) - 16000) <= 1)
check("faster-whisper 불러오기 (PyAV 없어도)", __import__("faster_whisper") is not None)

print("실패", fails, "개")
shutil.rmtree(_T, ignore_errors=True)
sys.exit(1 if fails else 0)
