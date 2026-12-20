# -*- coding: utf-8 -*-
"""회의 녹음 → 한국어 받아쓰기 (내 컴퓨터의 faster-whisper만 사용, 인터넷 전송 없음)

사용:
  python transcribe.py <녹음 파일 또는 폴더> [--model small|medium|경로]
  폴더를 주면 아직 받아쓰지 않은 mp3·m4a·wav 만 처리한다. 녹음 파일은 지우거나 바꾸지 않는다.
결과: content/회의록/받아쓰기/<녹음이름>.json, .txt
"""
import argparse, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

INBOX = paths.HOME / "녹음"
OUTDIR = paths.HOME / "받아쓰기"
MODELS = paths.FW
FFMPEG = paths.FFMPEG
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".mp4", ".aac", ".ogg", ".webm"}

GLOSSARY = paths.HOME / "용어집.txt"  # 사람 이름·용어 (한 줄에 하나, 받아쓰기 힌트)
WORD_UNSURE = 0.5        # 낱말 확신도가 이보다 낮으면 낱말 뒤에 (?)
LOGPROB_UNCLEAR = -1.0  # 구간 평균이 이보다 낮으면 [불분명]
NOSPEECH_UNCLEAR = 0.6   # 말소리 없음 확률이 높고 평균도 낮으면(-0.7) [불분명]


def ts(sec: float) -> str:
    sec = int(round(sec))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _av_shim():
    """faster-whisper 는 처음 불러올 때 PyAV(av)를 import 한다. 말결은 녹음을 직접 읽어서 넘기므로
    av 를 쓰지 않는다. 판매판에는 GPL 부품이 든 PyAV 를 넣지 않으므로, 없으면 빈 모듈로 대신한다."""
    try:
        import av  # noqa: F401
    except ImportError:
        import types
        sys.modules["av"] = types.ModuleType("av")


_av_shim()
NEED_FFMPEG = "이 녹음을 읽으려면 녹음 읽기 도구(FFmpeg)가 필요해요. 설정 화면에서 '녹음 읽기 도구'를 받아 주세요. (wav 파일은 없이도 돼요)"


def ffmpeg_exe():
    import shutil
    return str(FFMPEG) if FFMPEG.exists() else shutil.which("ffmpeg")


def _read_wav(path: Path):
    """파이썬 기본 wave 모듈로 wav(8·16·24·32비트 PCM)를 읽어 16kHz 모노로 바꾼다."""
    import wave, numpy as np
    with wave.open(str(path), "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) << 8 >> 8).astype(np.float32) / 8388608
    elif sw == 4:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    else:
        raise ValueError("읽을 수 없는 wav 형식이에요")
    x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:  # 길이에 맞춰 선형 보간 (회의 음성에는 충분)
        m = int(round(len(x) * 16000 / sr))
        x = np.interp(np.linspace(0, len(x) - 1, m), np.arange(len(x)), x).astype(np.float32)
    return x.astype(np.float32)


def load_audio(path: Path):
    """16kHz 모노 float 배열을 만든다(원본 파일은 읽기만 함).
    1) FFmpeg(설정 화면에서 받는 LGPL 빌드, 또는 PATH 의 ffmpeg) 2) 없으면 wav 는 직접 읽음
    3) 개발용으로 PyAV 가 깔려 있으면 그것으로 읽음 4) 다 안 되면 FFmpeg 를 받으라고 알림"""
    import subprocess, numpy as np
    exe = ffmpeg_exe()
    if exe:
        out = subprocess.run([exe, "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000",
                              "-f", "s16le", "-"], capture_output=True, check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0
    if Path(path).suffix.lower() == ".wav":
        try:
            return _read_wav(path)
        except Exception:
            pass
    av = sys.modules.get("av")
    if av is not None and hasattr(av, "open"):
        chunks = []
        with av.open(str(path)) as c:
            rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
            for fr in c.decode(audio=0):
                for r in rs.resample(fr):
                    chunks.append(r.to_ndarray().reshape(-1))
            for r in rs.resample(None):
                chunks.append(r.to_ndarray().reshape(-1))
        if not chunks:
            raise ValueError("녹음에서 소리를 찾지 못했어요")
        return np.concatenate(chunks).astype(np.float32) / 32768.0
    raise RuntimeError(NEED_FFMPEG)

def transcribe(path: Path, model_name: str) -> Path:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")  # 인터넷으로 모델을 받으러 가지 않게
    from faster_whisper import WhisperModel

    mpath = Path(model_name)
    if not mpath.exists():
        mpath = MODELS / model_name
    if not (mpath / "model.bin").exists():
        sys.exit(f"[오류] 받아쓰기 모델이 없습니다: {mpath}  (사용 설명서.md '모델 바꾸기' 참고)")

    t0 = time.time()
    model = WhisperModel(str(mpath), device="cpu", compute_type="int8")
    words = []
    if GLOSSARY.exists():
        words = [w.strip() for w in GLOSSARY.read_text(encoding="utf-8").splitlines()
                 if w.strip() and not w.startswith("#")]
    prompt = ("회의 녹음. 자주 나오는 말: " + ", ".join(words) + ".") if words else None
    segs, info = model.transcribe(
        load_audio(path), language="ko", beam_size=5,
        vad_filter=False,                 # onnxruntime 이 이 파이썬용으로 없어 VAD는 끔
        condition_on_previous_text=False,  # 앞 문장을 따라 지어내는 현상 줄이기
        word_timestamps=True,              # 낱말별 시간·확신도
        initial_prompt=prompt,             # 용어집 힌트 (용어집.txt 가 있을 때만)
    )
    rows, prev_end = [], None
    for s in segs:
        text = s.text.strip()
        if not text:
            continue
        unclear = s.avg_logprob < LOGPROB_UNCLEAR or (s.no_speech_prob > NOSPEECH_UNCLEAR and s.avg_logprob < -0.7)
        if s.words:
            text = "".join(w.word + ("(?)" if w.probability < WORD_UNSURE else "") for w in s.words).strip()
        w_start = s.words[0].start if s.words else s.start
        w_end = s.words[-1].end if s.words else s.end
        gap = 0.0 if prev_end is None else w_start - prev_end
        rows.append({
            "start": round(w_start, 2), "end": round(w_end, 2), "time": ts(w_start),
            "text": text, "unclear": bool(unclear), "gap_before": round(gap, 2),
            "avg_logprob": round(s.avg_logprob, 3), "no_speech_prob": round(s.no_speech_prob, 3),
        })
        prev_end = w_end

    OUTDIR.mkdir(parents=True, exist_ok=True)
    data = {
        "audio": str(path), "model": str(mpath.name), "language": info.language,
        "duration": round(info.duration, 1), "elapsed_sec": round(time.time() - t0, 1),
        "glossary": words,
        "note": "말한 사람은 구분하지 않음(로컬 화자 인식 없음). 구간마다 줄을 바꿈. (?)=확신 낮은 낱말",
        "segments": rows,
    }
    jpath = OUTDIR / f"{path.stem}.json"
    jpath.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"[{r['time']}] " + ("[불분명] " if r["unclear"] else "") + r["text"] for r in rows]
    (OUTDIR / f"{path.stem}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[완료] {path.name}: {len(rows)}구간, 길이 {data['duration']}초, 처리 {data['elapsed_sec']}초 → {jpath}")
    return jpath


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(INBOX))
    ap.add_argument("--model", default=os.environ.get("MEETING_MODEL", "small"))
    ap.add_argument("--force", action="store_true", help="이미 받아쓴 녹음도 다시")
    a = ap.parse_args()
    p = Path(a.target)
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.suffix.lower() in AUDIO_EXT)
        files = [f for f in files if a.force or not (OUTDIR / f"{f.stem}.json").exists()]
        if not files:
            print("[안내] 새로 받아쓸 녹음이 없습니다:", p)
        for f in files:
            transcribe(f, a.model)
    elif p.is_file():
        transcribe(p, a.model)
    else:
        sys.exit(f"[오류] 파일이나 폴더를 찾지 못했습니다: {p}")


if __name__ == "__main__":
    main()
