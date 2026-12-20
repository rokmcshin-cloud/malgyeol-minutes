# -*- coding: utf-8 -*-
"""말결 회의록 로컬 서버. 127.0.0.1 에서만 열리고, 바깥으로 아무것도 보내지 않는다.
실행: python server.py [--port 8765] [--no-browser]
"""
import argparse, json, mimetypes, os, re, shutil, sys, threading, time, traceback, urllib.parse, uuid, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import pipeline as P  # noqa: E402
import export as E  # noqa: E402
import ai  # noqa: E402
import setup_models as SM  # noqa: E402

STATIC = HERE / "static"
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".mp4", ".aac", ".ogg", ".webm", ".flac"}
JOBS, LOCK = {}, threading.Lock()
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def public(m):
    m = dict(m)
    m["speakers"] = [{k: v for k, v in s.items() if k != "vec"} for s in m["speakers"]]
    return m


def carry_todos(exclude_id=None):
    out = []
    for item in P.list_meetings():
        if item["id"] == exclude_id:
            continue
        m = P.load_meeting(item["id"])
        for i, t in enumerate(m.get("summary", {}).get("todos", [])):
            if not t.get("done"):
                out.append({"meeting": m["id"], "title": m["title"], "date": m["date"], "idx": i,
                            "owner": t.get("owner", ""), "task": t["task"], "due": t.get("due", "")})
    return out


def settings():
    try:
        return {"auto_ai": True, "template": "basic"} | json.loads((P.DATA / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"auto_ai": True, "template": "basic"}


def run_ai(jid, mid, tpl):
    def prog(p, msg):
        JOBS[jid].update(progress=round(p, 3), msg=msg)
    with LOCK:
        try:
            JOBS[jid].update(status="running", msg="AI가 요약 쓰는 중")
            m = P.load_meeting(mid)
            keep = {(t["task"]): t.get("done") for t in m.get("summary", {}).get("todos", [])}
            s = ai.summarize(m, tpl, prog)
            for t in s["todos"]:
                t["done"] = bool(keep.get(t["task"], False))
            m = P.load_meeting(mid); m["summary"] = s; m["template"] = tpl; P.save_meeting(m)
            JOBS[jid].update(status="done", meeting=mid, progress=1.0, msg="끝")
        except Exception as e:
            traceback.print_exc()
            JOBS[jid].update(status="error", msg=f"{e}")


def run_job(jid, path, speakers, model, title, tpl="basic"):
    def prog(p, msg):
        JOBS[jid].update(progress=round(p * (0.8 if use_ai else 1), 3), msg=msg)
    use_ai = ai.available() and settings().get("auto_ai", True)
    with LOCK:  # 한 번에 하나씩 (컴퓨터가 버벅이지 않게)
        try:
            JOBS[jid].update(status="running", msg="시작")
            m = P.process(path, speakers, model, title, progress=prog)
            if use_ai:  # 노션 AI처럼 정리가 끝나면 AI 요약까지
                try:
                    s = ai.summarize(m, tpl, lambda p, msg: JOBS[jid].update(progress=round(0.8 + 0.2 * p, 3), msg=msg))
                    m = P.load_meeting(m["id"]); m["summary"] = s; m["template"] = tpl; P.save_meeting(m)
                except Exception:
                    traceback.print_exc()  # AI 가 안 되면 규칙 요약을 그대로 둠
            JOBS[jid].update(status="done", meeting=m["id"], progress=1.0, msg="끝")
        except Exception as e:  # 화면에 이유를 보여 준다
            traceback.print_exc()
            JOBS[jid].update(status="error", msg=f"{type(e).__name__}: {e}")


class H(BaseHTTPRequestHandler):
    server_version = "Malgyeol/1.0"

    def log_message(self, fmt, *args):
        pass

    # ---- 공통 ----
    def guard(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ALLOWED_HOSTS:
            self.send_error(403, "localhost only"); return False
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlparse(origin).hostname not in ALLOWED_HOSTS:
            self.send_error(403, "bad origin"); return False
        return True

    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def jbody(self):
        b = self.body()
        return json.loads(b.decode("utf-8")) if b else {}

    def fail(self, msg, code=400):
        self.send_json({"error": msg}, code)

    def send_file(self, path: Path, ctype=None, download_name=None):
        size = path.stat().st_size
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng and (mm := re.match(r"bytes=(\d*)-(\d*)", rng)):
            if mm.group(1):
                start = int(mm.group(1)); end = int(mm.group(2)) if mm.group(2) else size - 1
            else:
                start = size - int(mm.group(2))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if download_name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(download_name))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start); left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                left -= len(chunk)

    def meeting_or_404(self, mid):
        if not re.fullmatch(r"m_[\w]+", mid) or not P.meeting_path(mid).exists():
            self.fail("회의를 찾지 못했어요", 404); return None
        return P.load_meeting(mid)

    # ---- GET ----
    def do_GET(self):
        if not self.guard():
            return
        u = urllib.parse.urlparse(self.path); path = urllib.parse.unquote(u.path); q = urllib.parse.parse_qs(u.query)
        try:
            if path in ("/", "/index.html"):
                return self.send_file(STATIC / "index.html", "text/html; charset=utf-8")
            if path.startswith("/static/"):
                f = (STATIC / path[len("/static/"):]).resolve()
                if STATIC.resolve() in f.parents and f.is_file():
                    return self.send_file(f)
                return self.fail("없음", 404)
            if path == "/api/meetings":
                return self.send_json(P.list_meetings())
            if path == "/api/recordings":
                P.REC.mkdir(parents=True, exist_ok=True)
                done = {Path(P.load_meeting(x["id"]).get("audio", "")).name for x in P.list_meetings()}
                files = [{"name": f.name, "size": f.stat().st_size, "processed": f.name in done,
                          "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))}
                         for f in sorted(P.REC.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True) if f.suffix.lower() in AUDIO_EXT]
                return self.send_json(files)
            if path.startswith("/api/meeting/"):
                m = self.meeting_or_404(path.split("/")[3])
                return m and self.send_json(public(m) | {"carry": carry_todos(m["id"])})
            if path.startswith("/api/audio/"):
                m = self.meeting_or_404(path.split("/")[3])
                if m:
                    a = Path(m["audio"])
                    return self.send_file(a) if a.exists() else self.fail("녹음 파일이 원래 자리에 없어요: " + str(a), 404)
                return
            if path.startswith("/api/job/"):
                j = JOBS.get(path.split("/")[3])
                return self.send_json(j) if j else self.fail("작업 없음", 404)
            if path == "/api/voices":
                return self.send_json([{"name": k, "count": v["count"], "updated": v["updated"]} for k, v in P.load_voices().items()])
            if path == "/api/todos":
                return self.send_json(carry_todos())
            if path == "/api/download":
                f = Path(q.get("path", [""])[0]).resolve()
                if P.HOME.resolve() in f.parents and f.is_file():
                    return self.send_file(f, download_name=f.name)
                return self.fail("내려받을 수 없는 파일", 403)
            if path == "/api/health":
                return self.send_json({"ok": True, "models": (P.MODELS / "small" / "model.bin").exists(), "ai": ai.available()})
            if path == "/api/setup":
                return self.send_json({"groups": SM.status(), "ai": ai.available(), "settings": settings(),
                                       "home": str(P.HOME), "models": str(SM.paths.TOOLS)})
            if path == "/api/templates":
                return self.send_json([{"id": k, "label": v["label"], "focus": v["focus"]} for k, v in ai.TEMPLATES.items()])
            self.fail("없음", 404)
        except Exception as e:
            traceback.print_exc(); self.fail(f"{type(e).__name__}: {e}", 500)

    # ---- POST / PUT / DELETE ----
    def do_POST(self):
        if not self.guard():
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        try:
            if path == "/api/upload":
                name = urllib.parse.unquote(self.headers.get("X-Filename") or "")
                name = re.sub(r"[\\/:*?\"<>|]", "_", Path(name).name)
                if Path(name).suffix.lower() not in AUDIO_EXT:
                    return self.fail("mp3·m4a·wav·webm 같은 녹음 파일만 올릴 수 있어요")
                P.REC.mkdir(parents=True, exist_ok=True)
                dest = P.REC / name; n = 1
                while dest.exists():
                    n += 1; dest = P.REC / f"{Path(name).stem}_{n}{Path(name).suffix}"
                left = int(self.headers.get("Content-Length") or 0)
                with open(dest, "wb") as f:
                    while left > 0:
                        chunk = self.rfile.read(min(1 << 16, left))
                        if not chunk:
                            break
                        f.write(chunk); left -= len(chunk)
                return self.send_json({"name": dest.name})
            if path == "/api/process":
                b = self.jbody()
                f = (P.REC / Path(b.get("file", "")).name)
                if not f.is_file():
                    return self.fail("녹음 파일을 찾지 못했어요")
                sp = b.get("speakers")
                sp = int(sp) if sp not in (None, "", "auto") else None
                if sp is not None and not 1 <= sp <= 10:
                    return self.fail("인원은 1~10명")
                jid = uuid.uuid4().hex[:10]
                JOBS[jid] = {"id": jid, "status": "queued", "progress": 0, "msg": "차례 기다리는 중", "file": f.name}
                tpl = b.get("template") if b.get("template") in ai.TEMPLATES else settings().get("template", "basic")
                threading.Thread(target=run_job, args=(jid, f, sp, b.get("model") or "small", b.get("title") or None, tpl), daemon=True).start()
                return self.send_json({"job": jid})
            if path == "/api/setup/download":
                g = self.jbody().get("group")
                if g not in SM.GROUPS:
                    return self.fail("없는 모델")
                SM.download_bg(g); return self.send_json({"ok": True})
            if path == "/api/settings":
                b = self.jbody(); s = settings()
                if "auto_ai" in b:
                    s["auto_ai"] = bool(b["auto_ai"])
                if b.get("template") in ai.TEMPLATES:
                    s["template"] = b["template"]
                P.DATA.mkdir(parents=True, exist_ok=True)
                (P.DATA / "settings.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
                return self.send_json(s)
            if path == "/api/ask":  # 노션 AI처럼 회의에 물어보기 (한 회의 또는 모든 회의)
                b = self.jbody()
                if not ai.available():
                    return self.fail("AI 모델이 아직 없어요. 설정에서 AI 모델을 내려받아 주세요.")
                if b.get("meeting"):
                    m = self.meeting_or_404(b["meeting"])
                    if not m:
                        return
                    ms = [m]
                else:
                    ms = [P.load_meeting(x["id"]) for x in P.list_meetings()][:30]
                    if not ms:
                        return self.fail("아직 회의가 없어요")
                return self.send_json(ai.ask(ms, b.get("question", "")))
            if path == "/api/quit":
                self.send_json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            m_ = re.fullmatch(r"/api/meeting/(m_\w+)/(\w+)", path)
            if m_:
                m = self.meeting_or_404(m_.group(1))
                if not m:
                    return
                act, b = m_.group(2), self.jbody()
                if act == "rename":       # 화자 이름 바꾸기: 전체 또는 이 줄만
                    name = (b.get("name") or "").strip()[:30]
                    if not name:
                        return self.fail("이름을 적어 주세요")
                    spk = int(b["spk"])
                    target = next((s for s in m["speakers"] if s["name"] == name and s["id"] != spk), None)
                    if b.get("scope") == "line":
                        line = next(l for l in m["lines"] if l["id"] == b["line"])
                        if target is None:
                            nid = max(s["id"] for s in m["speakers"]) + 1
                            target = {"id": nid, "name": name, "color": P.COLORS[len(m["speakers"]) % len(P.COLORS)], "matched": None, "vec": None}
                            m["speakers"].append(target)
                        line["spk"] = target["id"]
                    else:
                        if target is not None:  # 이미 있는 이름이면 두 화자를 합침
                            for l in m["lines"]:
                                if l["spk"] == spk:
                                    l["spk"] = target["id"]
                            m["speakers"] = [s for s in m["speakers"] if s["id"] != spk]
                        else:
                            for s in m["speakers"]:
                                if s["id"] == spk:
                                    s["name"] = name; s["matched"] = None
                        if b.get("remember"):
                            sp = next(s for s in m["speakers"] if s["name"] == name)
                            if sp.get("vec"):
                                P.remember_voice(name, sp["vec"])
                    used = {l["spk"] for l in m["lines"]}
                    m["speakers"] = [s for s in m["speakers"] if s["id"] in used]
                    P.save_meeting(m)
                    return self.send_json(public(m))
                if act == "remember":
                    sp = next((s for s in m["speakers"] if s["id"] == int(b["spk"])), None)
                    if not sp or not sp.get("vec"):
                        return self.fail("이 화자는 목소리가 짧아 기억할 수 없어요")
                    P.remember_voice(sp["name"], sp["vec"])
                    return self.send_json({"ok": True})
                if act == "resummarize":
                    m["summary"] = P.auto_summary(m); P.save_meeting(m)
                    return self.send_json(public(m))
                if act == "ai_summary":
                    if not ai.available():
                        return self.fail("AI 모델이 아직 없어요. 설정에서 AI 모델을 내려받아 주세요.")
                    tpl = b.get("template") if b.get("template") in ai.TEMPLATES else m.get("template") or settings().get("template", "basic")
                    jid = uuid.uuid4().hex[:10]
                    JOBS[jid] = {"id": jid, "status": "queued", "progress": 0, "msg": "차례 기다리는 중", "kind": "ai", "meeting": m["id"]}
                    threading.Thread(target=run_ai, args=(jid, m["id"], tpl), daemon=True).start()
                    return self.send_json({"job": jid})
                if act == "export":
                    fmt = b.get("fmt", "docx")
                    if fmt not in ("docx", "md", "txt", "srt"):
                        return self.fail("형식은 docx·md·txt·srt")
                    out = E.export(m, P.HOME, fmt, carry_todos(m["id"]) if fmt in ("docx", "md") else ())
                    return self.send_json({"path": str(out), "name": out.name})
                return self.fail("없는 동작", 404)
            if path == "/api/todo":
                b = self.jbody(); m = self.meeting_or_404(b["meeting"])
                if m:
                    m["summary"]["todos"][int(b["idx"])]["done"] = bool(b.get("done", True)); P.save_meeting(m)
                    return self.send_json({"ok": True})
                return
            self.fail("없음", 404)
        except Exception as e:
            traceback.print_exc(); self.fail(f"{type(e).__name__}: {e}", 500)

    def do_PUT(self):
        if not self.guard():
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        mm = re.fullmatch(r"/api/meeting/(m_\w+)", path)
        if not mm:
            return self.fail("없음", 404)
        m = self.meeting_or_404(mm.group(1))
        if not m:
            return
        b = self.jbody()
        if b.get("template") in ai.TEMPLATES:
            m["template"] = b["template"]
        for k in ("title", "date", "memo", "summary"):
            if k in b:
                m[k] = b[k]
        if "summary" in b:
            m["summary"]["auto"] = False if b.get("edited") else m["summary"].get("auto", False)
        if "lines" in b:  # 글자·화자·별표만 바꿀 수 있음
            by = {l["id"]: l for l in b["lines"]}
            ids = {s["id"] for s in m["speakers"]}
            for l in m["lines"]:
                if l["id"] in by:
                    n = by[l["id"]]
                    t = str(n.get("text", l["text"]))[:5000]
                    if t != l["text"]:
                        l["text"] = t
                        l["edited"] = True
                    l["hl"] = bool(n.get("hl", l.get("hl")))
                    if n.get("spk") in ids:
                        l["spk"] = n["spk"]
        P.save_meeting(m)
        self.send_json(public(m))

    def do_DELETE(self):
        if not self.guard():
            return
        path = urllib.parse.unquote(urllib.parse.urlparse(self.path).path)
        if path.startswith("/api/voices/"):
            P.forget_voice(path.split("/", 3)[3]); return self.send_json({"ok": True})
        mm = re.fullmatch(r"/api/meeting/(m_\w+)", path)
        if mm and P.meeting_path(mm.group(1)).exists():
            trash = P.DATA / "휴지통"; trash.mkdir(parents=True, exist_ok=True)
            shutil.move(str(P.meeting_path(mm.group(1))), str(trash / f"{mm.group(1)}.json"))  # 녹음 파일은 그대로 둠
            return self.send_json({"ok": True})
        self.fail("없음", 404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--auto-setup", action="store_true", help="꼭 필요한 받아쓰기 모델이 없으면 바로 받기 시작")
    a = ap.parse_args()
    if a.auto_setup:
        def first_setup():  # 꼭 필요한 것만 차례로: 녹음 읽기 도구 → 받아쓰기·화자 구분
            for g in ("ffmpeg", "base"):
                if not SM.have(g):
                    SM.download(g, log=lambda *x: None)
        threading.Thread(target=first_setup, daemon=True).start()
    P.DATA.mkdir(parents=True, exist_ok=True); P.REC.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"말결 회의록이 열렸어요: {url}  (이 창을 닫으면 꺼집니다)", flush=True)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
