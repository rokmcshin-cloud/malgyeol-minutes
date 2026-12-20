# -*- coding: utf-8 -*-
"""말결 회의록 폴더 위치.

- 망고 님 컴퓨터(Aside 안, content\\프로그램\\회의록)에서는 예전 그대로:
  모델 = .aside\\u\\0\\tools, 회의·녹음 = content\\회의록
- 그 밖의 곳(배포판 zip 을 푼 폴더)에서는 그 폴더 안에서 모두 해결:
  모델 = <프로그램 폴더>\\models, 회의·녹음 = <프로그램 폴더>\\회의록
- 환경변수로 바꿀 수 있음: MALGYEOL_MODELS(모델 폴더), MALGYEOL_HOME(회의 폴더)
"""
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
ASIDE = Path(r"C:\Users\Mango\.aside\u\0")
IN_ASIDE = HERE == (ASIDE / "content" / "프로그램" / "회의록").resolve() if ASIDE.exists() else False

if IN_ASIDE:
    TOOLS = ASIDE / "tools"
    HOME_DEFAULT = ASIDE / "content" / "회의록"
else:
    TOOLS = HERE / "models"
    HOME_DEFAULT = HERE / "회의록"

TOOLS = Path(os.environ.get("MALGYEOL_MODELS", TOOLS))
HOME = Path(os.environ.get("MALGYEOL_HOME", HOME_DEFAULT))
FW = TOOLS / "faster-whisper"      # 받아쓰기 모델 (small, large-v3-turbo)
SPK = TOOLS / "speaker"            # 화자 구분 모델 (silero VAD, CAM++)
FFMPEG = TOOLS / "ffmpeg" / "ffmpeg.exe"  # 있으면 씀, 없으면 PyAV 로 읽음
