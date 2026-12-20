# 말결 회의록 v1.1 · 쓰인 부품과 라이선스

확인일 2026-12-18. 프로그램 부품은 각 공식 저장소의 LICENSE 파일, 모델은 내려받는 곳의 모델 카드, `wheels` 폴더 부품은 각 wheel 안의 METADATA를 직접 읽어 확인했어요.

## 받아쓰기·화자 구분 (핵심)

| 부품 | 쓰는 곳 | 라이선스 | 확인한 곳 |
|---|---|---|---|
| faster-whisper 1.2.1 | 받아쓰기 엔진 | MIT (Copyright (c) 2023 SYSTRAN) | https://github.com/SYSTRAN/faster-whisper/blob/master/LICENSE |
| Whisper (OpenAI) | 받아쓰기 모델 원본 | MIT (Copyright (c) 2022 OpenAI) | https://github.com/openai/whisper/blob/main/LICENSE |
| Systran/faster-whisper-small | '빠르게' 모델 (처음 실행 때 내려받음) | MIT (모델 카드 license: mit) | https://huggingface.co/Systran/faster-whisper-small |
| deepdml/faster-whisper-large-v3-turbo-ct2 | '정확하게' 모델 (처음 실행 때 내려받음) | MIT (모델 카드 license: mit) | https://huggingface.co/deepdml/faster-whisper-large-v3-turbo-ct2 |
| sherpa-onnx 2.0.4 | 목소리 특징·말소리 구간 찾기 실행 | Apache-2.0 | https://github.com/k2-fsa/sherpa-onnx/blob/master/LICENSE |
| 3D-Speaker CAM++ (`3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx`) | 목소리 특징 모델 (처음 실행 때 sherpa-onnx 배포처에서 내려받음) | Apache-2.0. 원본 모델 iic/speech_campplus_sv_zh_en_16k-common_advanced 의 ModelScope 공식 모델 카드에서 "Apache License 2.0" 확인(2026-12-20) | https://modelscope.cn/models/iic/speech_campplus_sv_zh_en_16k-common_advanced , 저장소 https://github.com/modelscope/3D-Speaker/blob/main/LICENSE |
| FFmpeg 9.1 LGPL 공유 빌드 (BtbN FFmpeg-Builds, `ffmpeg.exe`+DLL) | 녹음 읽기(mp3·m4a·webm 등). **말결이 나눠 주지 않고** 설정 화면에서 사용자가 원래 배포처에서 처음 한 번 받음. 받은 폴더에 LICENSE.txt 도 같이 둠 | LGPL-2.1 이상 (GPL 부품을 넣지 않은 lgpl 빌드) | https://github.com/BtbN/FFmpeg-Builds/releases (파일 ffmpeg-n9.1-latest-win64-lgpl-shared-9.1.zip) |
| silero VAD (`silero_vad.onnx`) | 말소리 구간 찾기 모델 (처음 실행 때 내려받음) | MIT (Copyright (c) 2020-present Silero Team) | https://github.com/snakers4/silero-vad/blob/master/LICENSE |

## AI 요약·질문 (v1.1에서 추가, 확인일 2026-12-19)

| 부품 | 쓰는 곳 | 라이선스 | 확인한 곳 |
|---|---|---|---|
| llama.cpp (b13514, `llama-completion.exe`와 ggml DLL) | 내 컴퓨터에서 AI 모델 돌리기 (exe 안에 들어 있음) | MIT (Copyright (c) 2023-2024 The ggml authors) | https://github.com/ggml-org/llama.cpp/blob/master/LICENSE |
| LLVM OpenMP (`libomp.dll`) | llama.cpp 가 CPU 여러 개를 쓸 때 | Apache-2.0 WITH LLVM-exception (전문 `llama\LICENSE-LLVM-OpenMP` 동봉) | llama.cpp 배포 zip 안 LICENSE-LLVM-OpenMP |
| Qwen3-4B-Instruct-2507 (Q4_K_M GGUF, 약 2.5GB) | AI 요약·질문 모델 (설정 화면에서 처음 한 번 내려받음, exe 에는 안 넣음) | Apache-2.0 (Alibaba Qwen) | https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507 , 변환본 https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF |

## exe 실행기 (말결 회의록.exe)

| 부품 | 라이선스 |
|---|---|
| Python 3.15 실행 파일·표준 라이브러리 (exe 안에 들어 있음) | PSF License (전문 `python\LICENSE.txt` 동봉) |
| 실행기 코드(Launcher.cs, .NET Framework 4 기본 부품만 사용) | 망고 님 코드 |

모델 파일은 zip·exe에 넣지 않고 처음 실행 때 원래 배포처에서 받아요. 그래서 모델을 다시 나눠 주는 일은 없어요.

## wheels 폴더에 같이 넣은 파이썬 부품 (인터넷 없이 설치용)

| 부품 | 라이선스 |
|---|---|
| anyio 4.16.0 | MIT |
| click 8.5.1 | BSD-3-Clause |
| colorama 0.4.6 | BSD |
| ctranslate2 4.9.3 | MIT |
| faster-whisper 1.2.1 | MIT |
| filelock 4.6.2 | MIT |
| fsspec 2026.9.0 | BSD-3-Clause |
| h11 0.16.0 | MIT |
| hf-xet 1.8.2 | Apache-2.0 |
| httpcore2 2.18.1, httpx2 2.18.1, httpx2-jsfetch 1.0 | BSD-3-Clause |
| huggingface_hub 2.8.0 | Apache-2.0 |
| idna 3.22 | BSD-3-Clause |
| lxml 6.2.1 | BSD-3-Clause |
| numpy 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| packaging 26.4 | Apache-2.0 OR BSD-2-Clause |
| python-docx 1.2.0 | MIT |
| PyYAML 6.0.5 | MIT |
| setuptools 84.2.1 | MIT |
| sherpa-onnx 2.0.4, sherpa-onnx-core 2.0.4 | Apache-2.0 |
| tokenizers 0.23.3 | Apache-2.0 |
| tqdm 4.70.2 | MPL-2.0 AND MIT |
| truststore 0.10.5 | MIT |
| typing_extensions 4.16.0 | PSF-2.0 |

각 부품의 라이선스 전문은 wheel 파일 안 `*.dist-info/LICENSE*` 에 그대로 들어 있어요(wheel 을 고치지 않았어요).

## 주의 (공개·판매 전에 다시 볼 것) · 2026-12-20 정리

1. **PyAV(GPL 부품 포함)는 v1.1.1 부터 뺐어요.** `av-19.1.0` wheel 에는 libx264·libx265(GPL)가 들어 있어서 배포판·exe 에서 지웠어요(wheel 은 `G:\AsideWorkspace\malgyeol_exe\removed\` 에 따로 둠). 녹음은 ① 설정 화면에서 받는 FFmpeg LGPL 빌드 ② FFmpeg 가 없으면 wav 는 파이썬 기본 wave 모듈로 읽어요. faster-whisper 가 처음 불러올 때 찾는 `av` 는 빈 모듈로 대신해요(말결은 녹음을 직접 읽어 넘기므로 faster-whisper 의 녹음 읽기를 쓰지 않음). PyAV 없는 새 폴더에서 점검 24개 통과, 1분 8초 시연 녹음 정리(3명·11줄) 확인.
2. **FFmpeg 는 나눠 주지 않아요.** 사용자가 BtbN 배포처에서 직접 받으므로 말결 판매 묶음에 LGPL 소스 제공 의무가 생기지 않아요. 나중에 FFmpeg 를 exe 안에 넣으려면 LGPL 조건(라이선스 전문, 해당 버전 소스 받을 곳 안내, DLL 교체 가능)을 지켜야 해요.
3. **Apache-2.0 부품**(sherpa-onnx, 3D-Speaker 모델, Qwen3 등)은 고치지 않고 그대로 쓰고 있어요. 판매 묶음에는 이 문서(LICENSES.md)와 Python 의 LICENSE.txt, llama 폴더의 LICENSE-LLVM-OpenMP 를 같이 넣어요.
4. 'Whisper', 'CAM++', 'Qwen' 같은 이름은 각 회사·연구팀 것이라, 상품 이름이나 광고에서 공식 제품처럼 쓰지 않아요("Whisper 기반" 같은 설명 정도만).
5. 3D-Speaker CAM++ 모델 카드: ModelScope 공식 페이지에서 Apache License 2.0 확인 완료(2026-12-20). 판매 전 다시 볼 항목에서 뺐어요.
## 말결 회의록 자체

말결 회의록 프로그램 코드(server.py, pipeline.py, diarize.py, export.py, transcribe.py, make_minutes.py, setup_models.py, paths.py, static)는 망고 님이 만든 것으로, 공개·판매 조건은 아직 정하지 않았어요. 선택지는 `라이선스_선택지.md`, 어디에 얼마로 올릴지는 사옥 결재 [택1]로 정해요.
