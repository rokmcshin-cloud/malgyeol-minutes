# -*- coding: utf-8 -*-
"""모델 파일이 있는지 확인하고, 없으면 한 번만 내려받는다. 녹음이나 회의 내용은 어디에도 보내지 않는다.
python setup_models.py [--check] [--all]
  기본: 받아쓰기(빠르게·정확하게)와 화자 구분 모델
  --all: AI 요약·질문 모델(약 2.5GB)까지
화면(설정 > 모델)에서도 같은 일을 한다: server.py 가 GROUPS·download() 를 쓴다.
"""
import sys, threading, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

FW = paths.FW / "small"
SPK = paths.SPK
TURBO = paths.FW / "large-v3-turbo"
LLM = paths.TOOLS / "llm"
HF = "https://huggingface.co/Systran/faster-whisper-small/resolve/main/"
GH = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
TB = "https://huggingface.co/deepdml/faster-whisper-large-v3-turbo-ct2/resolve/main/"
QW = "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/"
FF = paths.FFMPEG.parent
# FFmpeg LGPL 공유 빌드 (BtbN). 말결은 FFmpeg 를 함께 나눠 주지 않고, 사용자가 처음 한 번 원래 배포처에서 받는다.
FF_URLS = ["https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-win64-lgpl-shared-9.1.zip",
           "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-lgpl-shared.zip"]

GROUPS = {
    "ffmpeg": {"label": "녹음 읽기 도구 (FFmpeg, LGPL)", "need": True, "size_mb": 85, "unzip": True,
               "files": [(FF / "ffmpeg.exe", FF_URLS)]},
    "base": {"label": "받아쓰기(빠르게)·화자 구분", "need": True, "size_mb": 520, "files": [
        (FW / "config.json", HF + "config.json"),
        (FW / "tokenizer.json", HF + "tokenizer.json"),
        (FW / "vocabulary.txt", HF + "vocabulary.txt"),
        (FW / "model.bin", HF + "model.bin"),
        (SPK / "silero_vad.onnx", GH + "asr-models/silero_vad.onnx"),
        (SPK / "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
         GH + "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"),
    ]},
    "turbo": {"label": "받아쓰기(정확하게)", "need": False, "size_mb": 1620, "files": [
        (TURBO / "config.json", TB + "config.json"),
        (TURBO / "preprocessor_config.json", TB + "preprocessor_config.json"),
        (TURBO / "tokenizer.json", TB + "tokenizer.json"),
        (TURBO / "vocabulary.json", TB + "vocabulary.json"),
        (TURBO / "model.bin", TB + "model.bin"),
    ]},
    "ai": {"label": "AI 요약·질문 (Qwen3 4B)", "need": False, "size_mb": 2500, "files": [
        (LLM / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf", QW + "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
    ]},
}
STATE = {}  # 그룹별 내려받기 상태 (화면용)


def have(group):
    if group == "ffmpeg":
        import shutil
        return paths.FFMPEG.exists() or bool(shutil.which("ffmpeg"))
    if group == "ai":
        import ai
        return ai.model_file() is not None
    return all(p.exists() and p.stat().st_size > 0 for p, _ in GROUPS[group]["files"])


def status():
    out = []
    for k, g in GROUPS.items():
        st = STATE.get(k, {})
        out.append({"id": k, "label": g["label"], "need": g["need"], "size_mb": g["size_mb"], "have": have(k),
                    "state": st.get("state", ""), "progress": st.get("progress", 0), "msg": st.get("msg", "")})
    return out


def _fetch(url, dest: Path, on_bytes):
    """이어받기 되는 내려받기 (.part 파일)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    have_n = tmp.stat().st_size if tmp.exists() else 0
    hdr = {"User-Agent": "Malgyeol/1.1"}
    if have_n:
        hdr["Range"] = f"bytes={have_n}-"
    with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=60) as r:
        if have_n and r.status != 206:
            have_n = 0
        total = have_n + int(r.headers.get("Content-Length") or 0)
        with open(tmp, "ab" if have_n else "wb") as f:
            done = have_n
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b); done += len(b); on_bytes(done, total)
    tmp.replace(dest)


def _fetch_zip(urls, dest_dir: Path, on_bytes):
    """zip 을 받아 bin 폴더의 ffmpeg.exe 와 DLL 만 꺼낸다 (ffplay·ffprobe·문서는 버림, LICENSE 는 둠)."""
    import zipfile
    last = None
    for u in ([urls] if isinstance(urls, str) else urls):
        z = dest_dir / "_download.zip"
        try:
            _fetch(u, z, on_bytes)
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    base = n.rsplit("/", 1)[-1]
                    if ("/bin/" in n and (base == "ffmpeg.exe" or base.lower().endswith(".dll"))) or base.upper().startswith("LICENSE"):
                        (dest_dir / base).write_bytes(zf.read(n))
            z.unlink()
            if (dest_dir / "ffmpeg.exe").exists():
                return
            last = RuntimeError("zip 안에 ffmpeg.exe 가 없어요")
        except Exception as e:  # 이 주소가 없어졌으면 다음 주소
            last = e
            z.unlink(missing_ok=True)
            (z.with_suffix(".zip.part")).unlink(missing_ok=True)
    raise last


def download(group, log=print):
    g = GROUPS[group]
    files = [(p, u) for p, u in g["files"] if not (p.exists() and p.stat().st_size > 0)]
    STATE[group] = {"state": "running", "progress": 0, "msg": "준비 중"}
    base = [0.0]
    try:
        for p, u in files:
            def on_bytes(done, total, p=p):
                STATE[group].update(progress=min(0.99, (base[0] + done / 1e6) / g["size_mb"]),
                                    msg=f"{p.name} {done / 1e6:,.0f}/{total / 1e6:,.0f}MB")
            log(f"내려받는 중: {p.name}")
            if g.get("unzip"):
                _fetch_zip(u, p.parent, on_bytes)
            else:
                _fetch(u, p, on_bytes)
            base[0] += g["size_mb"] if g.get("unzip") else p.stat().st_size / 1e6
        STATE[group] = {"state": "done", "progress": 1, "msg": "준비 완료"}
        return True
    except Exception as e:
        STATE[group] = {"state": "error", "progress": 0, "msg": f"내려받지 못했어요(인터넷 연결 확인): {e}"}
        log(f"[실패] {e}")
        return False


def download_bg(group):
    if STATE.get(group, {}).get("state") == "running":
        return
    STATE[group] = {"state": "running", "progress": 0, "msg": "준비 중"}
    threading.Thread(target=download, args=(group, lambda *a: None), daemon=True).start()


def main():
    groups = ["ffmpeg", "base", "turbo"] + (["ai"] if "--all" in sys.argv else [])
    missing = [k for k in groups if not have(k)]
    if not missing:
        print("모델 준비 완료")
        return 0
    if "--check" in sys.argv:
        print("없는 모델:", *[GROUPS[k]["label"] for k in missing])
        return 1
    for k in missing:
        if not download(k):
            return 1
    print("모델 준비 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
