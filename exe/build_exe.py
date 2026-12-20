# -*- coding: utf-8 -*-
"""말결 회의록.exe 만들기: python exe\\build_exe.py  (결과: G:\\AsideWorkspace\\프로그램\\말결회의록\\말결 회의록.exe)
1) 꾸러미(파이썬 실행 파일·표준 라이브러리, wheels 부품, 프로그램, llama.cpp) 만들기
2) payload.zip 으로 묶기  3) csc.exe 로 Launcher.cs 와 함께 exe 하나로 컴파일
"""
import os, shutil, subprocess, sys, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
APP = HERE.parent
RT = Path(sys.base_prefix)  # 파이썬 3.15 (Aside 런타임)
LL = Path(r"C:\Users\Mango\.aside\u\0\tools\llama\bin")
WORK = Path(r"G:\AsideWorkspace\malgyeol_exe")
OUT = Path(r"G:\AsideWorkspace\프로그램\말결회의록")
FW = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319")
P = WORK / "payload"
shutil.rmtree(P, ignore_errors=True); (P / "python").mkdir(parents=True)
for f in ["python.exe", "pythonw.exe", "python3.dll", f"python{sys.version_info[0]}{sys.version_info[1]}.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"]:
    shutil.copy2(RT / f, P / "python" / f)
shutil.copytree(RT / "DLLs", P / "python" / "DLLs", ignore=lambda d, n: [x for x in n if x.lower().startswith(("_tkinter", "tcl", "tk")) or x == "__pycache__"])
SKIP = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "__pycache__", "venv", "pydoc_data"}
shutil.copytree(RT / "Lib", P / "python" / "Lib", ignore=lambda d, n: [x for x in n if x in SKIP])
(P / "python" / f"python{sys.version_info[0]}{sys.version_info[1]}._pth").write_text("DLLs\nLib\n..\\site\n..\\app\nimport site\n", encoding="utf-8")
site = P / "site"; site.mkdir()
for w in sorted((APP / "wheels").glob("*.whl")):
    with zipfile.ZipFile(w) as z:
        z.extractall(site)
for d in list(site.glob("*.data")):
    for sub in ("purelib", "platlib"):
        if (d / sub).exists():
            shutil.copytree(d / sub, site, dirs_exist_ok=True)
    shutil.rmtree(d)
app = P / "app"; app.mkdir()
for f in APP.glob("*.py"):
    shutil.copy2(f, app / f.name)
for f in ["용어집_예시.txt", "LICENSES.md", "사용 설명서.md"]:
    shutil.copy2(APP / f, app / f)
shutil.copytree(APP / "static", app / "static")
keep = lambda n: not ((n.endswith(".exe") and n != "llama-completion.exe") or (n.endswith("-impl.dll") and n != "llama-completion-impl.dll"))
shutil.copytree(LL, app / "llama", ignore=lambda d, n: [x for x in n if not keep(x)])
Z = WORK / "payload.zip"
with zipfile.ZipFile(Z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for f in sorted(P.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            z.write(f, f.relative_to(P).as_posix())
print("payload.zip", round(Z.stat().st_size / 1e6), "MB")
OUT.mkdir(parents=True, exist_ok=True)
exe = WORK / "malgyeol.exe"
args = [str(FW / "csc.exe"), "/nologo", "/codepage:65001", "/target:winexe", "/platform:x64", "/optimize+", f"/out:{exe}",
        f"/win32icon:{HERE / 'logo.ico'}", f"/resource:{Z},payload.zip", "/r:System.dll", "/r:System.Drawing.dll",
        "/r:System.Windows.Forms.dll", f"/r:{FW / 'System.IO.Compression.dll'}", f"/r:{FW / 'System.IO.Compression.FileSystem.dll'}", str(HERE / "Launcher.cs")]
r = subprocess.run(args, capture_output=True, text=True)
print("csc", r.returncode, r.stdout.strip()[:2000], r.stderr.strip()[:500])
if r.returncode == 0:
    shutil.copy2(exe, OUT / "말결 회의록.exe")
    shutil.copy2(APP / "사용 설명서.md", OUT / "사용 설명서.md")
    shutil.copy2(APP / "LICENSES.md", OUT / "LICENSES.md")
    print("exe", OUT / "말결 회의록.exe", round((OUT / "말결 회의록.exe").stat().st_size / 1e6), "MB")