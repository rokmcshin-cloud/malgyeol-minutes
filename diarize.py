# -*- coding: utf-8 -*-
"""화자 구분 (내 컴퓨터에서만, sherpa-onnx: pyannote 분할 + 목소리 특징 묶기)

- diarize(samples, num_speakers=None) -> [(start, end, spk_index)]
- assign_words(segments, words) -> 받아쓰기 낱말마다 화자를 붙이고, 화자가 바뀌는 곳에서 줄을 나눔
- embed(samples, start, end) -> 목소리 특징(보이스매칭용)
"""
import sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402

SPK = paths.SPK
SEG_MODEL = SPK / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
EMB_MODELS = {
    "campplus": SPK / "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",
    "eres2netv2": SPK / "3dspeaker_speech_eres2netv2_sv_zh-cn_16k-common.onnx",
    "resnet34": SPK / "wespeaker_en_voxceleb_resnet34_LM.onnx",
}
DEFAULT_EMB = "campplus"
DEFAULT_THRESHOLD = 0.6
SR = 16000

_cache = {}


def _diarizer(emb, num_speakers, threshold):
    import sherpa_onnx as so
    key = (emb, num_speakers, threshold)
    if key not in _cache:
        cfg = so.OfflineSpeakerDiarizationConfig(
            segmentation=so.OfflineSpeakerSegmentationModelConfig(
                pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(SEG_MODEL)), num_threads=4),
            embedding=so.SpeakerEmbeddingExtractorConfig(model=str(EMB_MODELS[emb]), num_threads=4),
            clustering=so.FastClusteringConfig(num_clusters=num_speakers or -1, threshold=threshold),
            min_duration_on=0.3, min_duration_off=0.5,
        )
        if not cfg.validate():
            raise RuntimeError("화자 구분 설정 오류 (모델 파일 확인)")
        _cache[key] = so.OfflineSpeakerDiarization(cfg)
    return _cache[key]


def diarize(samples, num_speakers=None, threshold=DEFAULT_THRESHOLD, emb=DEFAULT_EMB, progress=None):
    sd = _diarizer(emb, num_speakers, threshold)
    cb = None
    if progress:
        def cb(done, total):
            progress(done / max(total, 1)); return 0
    res = sd.process(np.ascontiguousarray(samples, dtype=np.float32), callback=cb).sort_by_start_time()
    segs = [(r.start, r.end, r.speaker) for r in res]
    # 화자 번호를 처음 말한 순서대로 0,1,2… 로 다시 매김
    order = {}
    for _, _, s in segs:
        order.setdefault(s, len(order))
    return [(a, b, order[s]) for a, b, s in segs]


_ext = {}


def embed(samples, start, end, emb=DEFAULT_EMB):
    import sherpa_onnx as so
    if emb not in _ext:
        _ext[emb] = so.SpeakerEmbeddingExtractor(so.SpeakerEmbeddingExtractorConfig(model=str(EMB_MODELS[emb]), num_threads=4))
    ex = _ext[emb]
    st = ex.create_stream()
    st.accept_waveform(SR, np.ascontiguousarray(samples[int(start * SR):int(end * SR)], dtype=np.float32))
    st.input_finished()
    v = np.array(ex.compute(st), dtype=np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def speaker_at(segs, t0, t1):
    """[t0,t1] 구간과 가장 많이 겹치는 화자. 겹침이 없으면 가장 가까운 구간의 화자."""
    best, bo = None, 0.0
    for a, b, s in segs:
        o = min(b, t1) - max(a, t0)
        if o > bo:
            best, bo = s, o
    if best is None and segs:
        mid = (t0 + t1) / 2
        best = min(segs, key=lambda x: min(abs(x[0] - mid), abs(x[1] - mid)))[2]
    return best


def assign_words(segs, words, min_run=0.6):
    """words: [{start,end,word,prob}] → 화자가 바뀌는 곳에서 나눈 줄 목록.
    너무 짧게 튀는 화자(min_run초 미만, 앞뒤가 같은 화자)는 앞뒤 화자로 메움."""
    if not words:
        return []
    labs = [speaker_at(segs, w["start"], w["end"]) for w in words]
    # 짧게 튀는 구간 메우기
    i = 0
    while i < len(labs):
        j = i
        while j + 1 < len(labs) and labs[j + 1] == labs[i]:
            j += 1
        dur = words[j]["end"] - words[i]["start"]
        if 0 < i and j + 1 < len(labs) and labs[i - 1] == labs[j + 1] and dur < min_run:
            for k in range(i, j + 1):
                labs[k] = labs[i - 1]
        i = j + 1
    lines, cur = [], None
    for w, s in zip(words, labs):
        gap = 0 if cur is None else w["start"] - cur["end"]
        if cur is None or s != cur["spk"] or gap > 2.0:
            cur = {"spk": s, "start": w["start"], "end": w["end"], "words": []}
            lines.append(cur)
        cur["words"].append(w)
        cur["end"] = w["end"]
    return lines


# ======================= 자체 방식 (기본) =======================
# 말소리 구간(silero VAD) → 1.5초 창마다 목소리 특징 → 스펙트럴 묶기(인원 자동 추정) → 겹치는 창 투표로 경계 다듬기
# 벤치마크(bench/)에서 sherpa 기본 방식보다 화자 오류가 적어 기본으로 씀.
VAD_MODEL = SPK / "silero_vad.onnx"
WIN, HOP = 1.5, 0.75


def speech_regions(x):
    import sherpa_onnx as so
    cfg = so.VadModelConfig()
    cfg.silero_vad.model = str(VAD_MODEL)
    cfg.silero_vad.min_silence_duration = 0.2
    cfg.silero_vad.min_speech_duration = 0.2
    cfg.silero_vad.threshold = 0.45
    cfg.silero_vad.max_speech_duration = 30
    cfg.sample_rate = SR
    vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=120)
    ws = cfg.silero_vad.window_size
    out = []
    for i in range(0, len(x), ws):
        vad.accept_waveform(np.ascontiguousarray(x[i:i + ws], dtype=np.float32))
        while not vad.empty():
            s = vad.front; out.append((s.start / SR, (s.start + len(s.samples)) / SR)); vad.pop()
    vad.flush()
    while not vad.empty():
        s = vad.front; out.append((s.start / SR, (s.start + len(s.samples)) / SR)); vad.pop()
    return out


def windows(regions):
    w = []
    for a, b in regions:
        d = b - a
        if d < 0.4:
            continue
        if d <= WIN + 0.5:
            w.append((a, b)); continue
        t = a
        while t + WIN < b:
            w.append((t, t + WIN)); t += HOP
        w.append((b - WIN, b))
    return w


def _kmeans(X, k, iters=60, seeds=6):
    rng = np.random.default_rng(0); best, bl = np.inf, None
    for _ in range(seeds):
        C = [X[rng.integers(len(X))]]
        for _ in range(1, k):  # k-means++
            d = np.min(((X[:, None, :] - np.array(C)[None]) ** 2).sum(-1), axis=1)
            C.append(X[rng.choice(len(X), p=d / d.sum())] if d.sum() > 0 else X[rng.integers(len(X))])
        C = np.array(C)
        for _ in range(iters):
            lab = ((X[:, None, :] - C[None]) ** 2).sum(-1).argmin(1)
            newC = np.array([X[lab == j].mean(0) if (lab == j).any() else C[j] for j in range(k)])
            if np.allclose(newC, C):
                break
            C = newC
        inertia = ((X - C[lab]) ** 2).sum()
        if inertia < best:
            best, bl = inertia, lab
    return bl


def spectral(E, k=None, max_k=10, pval=None):
    N = len(E)
    S = E @ E.T
    keep = max(4, int(round((pval or 0.12) * N)))
    A = np.zeros_like(S)
    idx = np.argsort(-S, axis=1)[:, :keep]
    rows = np.arange(N)[:, None]
    A[rows, idx] = S[rows, idx]
    A = 0.5 * (A + A.T)
    A[A < 0] = 0
    L = np.diag(A.sum(1)) - A
    lam, vec = np.linalg.eigh(L)
    if k is None:
        gaps = np.diff(lam[:max_k + 1])
        k = int(np.argmax(gaps[:max_k])) + 1
    k = max(1, min(k, N))
    if k == 1:
        return np.zeros(N, int)
    return _kmeans(vec[:, :k], k)


def _agglo(E, thr):
    """평균 연결 묶기 (창이 적을 때)."""
    cl = [[i] for i in range(len(E))]
    S = E @ E.T
    while len(cl) > 1:
        best, bi, bj = -2, 0, 0
        for i in range(len(cl)):
            for j in range(i + 1, len(cl)):
                v = S[np.ix_(cl[i], cl[j])].mean()
                if v > best:
                    best, bi, bj = v, i, j
        if best < thr:
            break
        cl[bi] += cl.pop(bj)
    lab = np.zeros(len(E), int)
    for c, members in enumerate(cl):
        lab[members] = c
    return lab


def diarize_own(samples, num_speakers=None, emb=DEFAULT_EMB, progress=None, merge_sim=0.78, pval=None):
    x = np.ascontiguousarray(samples, dtype=np.float32)
    regions = speech_regions(x)
    W = windows(regions)
    if not W:
        return []
    E = []
    for i, (a, b) in enumerate(W):
        E.append(embed(x, a, b, emb))
        if progress and i % 20 == 0:
            progress(i / len(W))
    E = np.array(E)
    if len(W) < 12:
        lab = _agglo(E, 0.5) if num_speakers is None else spectral(E, num_speakers)
    else:
        lab = spectral(E, num_speakers, pval=pval)
    # 인원을 자동으로 찾을 때: 너무 닮은 묶음은 합치고, 아주 작은 묶음은 가까운 쪽으로
    if num_speakers is None:
        changed = True
        while changed:
            changed = False
            ks = sorted(set(lab))
            cent = {k: E[lab == k].mean(0) / (np.linalg.norm(E[lab == k].mean(0)) + 1e-9) for k in ks}
            for i, a in enumerate(ks):
                for b in ks[i + 1:]:
                    if float(cent[a] @ cent[b]) > merge_sim:
                        lab[lab == b] = a; changed = True; break
                if changed:
                    break
        ks = sorted(set(lab)); sizes = {k: (lab == k).sum() for k in ks}
        big = [k for k in ks if sizes[k] >= max(3, 0.03 * len(lab))]
        if big:
            cent = {k: E[lab == k].mean(0) for k in big}
            for i in range(len(lab)):
                if lab[i] not in big:
                    lab[i] = max(big, key=lambda k: float(E[i] @ cent[k]))
    # 0.1초 칸마다 겹치는 창들의 투표
    step = 0.1
    T = int(np.ceil(len(x) / SR / step)) + 1
    K = int(lab.max()) + 1
    votes = np.zeros((T, K))
    for (a, b), k in zip(W, lab):
        votes[int(a / step):int(b / step) + 1, k] += 1
    speech = np.zeros(T, bool)
    for a, b in regions:
        speech[int(a / step):int(b / step) + 1] = True
    frame = np.where(speech & (votes.sum(1) > 0), votes.argmax(1), -1)
    segs, cur = [], None
    for t, k in enumerate(frame):
        if k < 0:
            if cur:
                segs.append(cur); cur = None
            continue
        if cur and cur[2] == k:
            cur[1] = (t + 1) * step
        else:
            if cur:
                segs.append(cur)
            cur = [t * step, (t + 1) * step, int(k)]
    if cur:
        segs.append(cur)
    order = {}
    for _, _, s in segs:
        order.setdefault(s, len(order))
    if progress:
        progress(1.0)
    return [(a, b, order[s]) for a, b, s in segs]
