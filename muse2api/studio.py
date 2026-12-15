"""YouTube Studio: từ link YouTube → (1) story tiếng Anh 5–10k từ, (2) video ngắn 5–20 giây.

Chạy nền trên server (đóng trang vẫn chạy). Gọi lại chính API của muse2api qua 127.0.0.1
(/v1/chat/completions, /v1/videos) nên dùng chung hàng đợi, xoay vòng tài khoản và proxy.
"""
from __future__ import annotations

import base64
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from typing import Any, Callable

import requests
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

ALLOWED_CLIP_SECONDS = (5, 6, 8, 10)
YT_ID_RE = re.compile(r"(?:v=|/shorts/|youtu\.be/|/embed/|/live/)([A-Za-z0-9_-]{11})")


# ------------------------------------------------------------------ YouTube
def normalize_proxy(raw: str | None) -> str | None:
    """Proxy để lấy phụ đề/thumbnail. Trống → None (chạy thẳng).
    Nhận: host:port:user:pass | user:pass@host:port | host:port | http(s)/socks5(h)://..."""
    from urllib.parse import quote
    s = (raw or "").strip()
    if not s:
        return None
    if re.match(r"^[a-z0-9+]+://", s, re.I):
        return s
    m = re.match(r"^([^:@\s]+):(\d{1,5}):([^:]+):(.+)$", s)
    if m:
        return f"http://{quote(m.group(3), safe='')}:{quote(m.group(4), safe='')}@{m.group(1)}:{m.group(2)}"
    if re.match(r"^[^:@\s]+:\d{1,5}$", s) or "@" in s:
        return "http://" + s
    raise ValueError("Proxy không đúng dạng (host:port:user:pass, user:pass@host:port, host:port hoặc link đầy đủ)")


def _px(proxy: str | None) -> dict:
    return {"proxies": {"http": proxy, "https": proxy}} if proxy else {}


def mask_proxy(proxy: str | None) -> str:
    return re.sub(r"//([^:/@]+):[^@]*@", r"//\1:***@", proxy or "")


def youtube_id(url: str) -> str:
    url = (url or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url):
        return url
    m = YT_ID_RE.search(url)
    if not m:
        raise ValueError(f"Không nhận ra link YouTube: {url[:80]}")
    return m.group(1)


def youtube_title(vid: str, proxy: str | None = None) -> str:
    try:
        r = requests.get("https://www.youtube.com/oembed",
                         params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
                         timeout=15, **_px(proxy))
        if r.ok:
            return str(r.json().get("title") or "")
    except Exception:
        pass
    return ""


def youtube_transcript(vid: str, max_chars: int, proxy: str | None = None) -> tuple[str, str]:
    """Trả về (transcript, mã ngôn ngữ). Ưu tiên tiếng Anh, rồi bản gốc bất kỳ."""
    from youtube_transcript_api import YouTubeTranscriptApi
    if proxy:
        from youtube_transcript_api.proxies import GenericProxyConfig
        api = YouTubeTranscriptApi(proxy_config=GenericProxyConfig(http_url=proxy, https_url=proxy))
    else:
        api = YouTubeTranscriptApi()
    tlist = api.list(vid)
    chosen = None
    for finder in (lambda: tlist.find_manually_created_transcript(["en", "en-US", "en-GB"]),
                   lambda: tlist.find_generated_transcript(["en", "en-US", "en-GB"])):
        try:
            chosen = finder()
            break
        except Exception:
            continue
    if chosen is None:
        chosen = next(iter(tlist))
    parts = chosen.fetch()
    text = " ".join(s.text.replace("\n", " ").strip() for s in parts if s.text.strip())
    text = re.sub(r"\s+", " ", text).strip()
    if max_chars and len(text) > max_chars:
        cut = text[:max_chars]
        sp = cut.rfind(" ")
        text = cut[:sp] if sp > max_chars * 0.8 else cut
    return text, chosen.language_code


def youtube_thumbnail(vid: str, proxy: str | None = None) -> str | None:
    """Ảnh thumbnail dạng data URL; None nếu không lấy được."""
    for name in ("maxresdefault", "sddefault", "hqdefault"):
        try:
            r = requests.get(f"https://i.ytimg.com/vi/{vid}/{name}.jpg", timeout=15, **_px(proxy))
            if r.status_code == 200 and len(r.content) > 3000:
                return "data:image/jpeg;base64," + base64.b64encode(r.content).decode()
        except Exception:
            continue
    return None


# ------------------------------------------------------------------ helpers
def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9'’-]+", text or ""))


def slugify(s: str, n: int = 50) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", s or "").strip("-").lower()
    return (s[:n].strip("-") or "story")


def extract_json(text: str) -> Any:
    text = text or ""
    m = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("Muse không trả về JSON")
    end = max(text.rfind("}"), text.rfind("]"))
    return json.loads(text[start:end + 1])


def clean_story_text(text: str) -> str:
    text = (text or "").strip()
    text = re.sub(r"^```\w*\s*|\s*```$", "", text).strip()
    lines = text.splitlines()
    # bỏ câu dẫn kiểu "Here is chapter 3:" ở đầu
    while lines and re.match(r"^\s*(sure|certainly|here(’|')?s|here is|below is|okay)\b.*:?\s*$", lines[0], re.I):
        lines.pop(0)
    while lines and re.match(r"^\s*(\*\*)?\s*chapter\s+\d+.*$", lines[0], re.I):
        lines.pop(0)
    return "\n".join(lines).strip()


def clip_plan(total: int) -> list[int]:
    """≤10s → 1 clip; >10s → chia đều thành các clip ≤10s."""
    total = max(5, min(int(total or 15), 30))
    if total <= 10:
        return [max([d for d in ALLOWED_CLIP_SECONDS if d <= total] or [5])]
    n = math.ceil(total / 10)
    each = math.ceil(total / n)
    dur = next((d for d in ALLOWED_CLIP_SECONDS if d >= each), 10)
    return [dur] * n


def ffmpeg_bin() -> str | None:
    return shutil.which("ffmpeg")


def last_frame_dataurl(video_path: str) -> str | None:
    ff = ffmpeg_bin()
    if not ff:
        return None
    out = video_path + ".last.jpg"
    try:
        subprocess.run([ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-sseof", "-0.3",
                        "-i", video_path, "-frames:v", "1", "-q:v", "3", out],
                       check=True, timeout=60, capture_output=True)
        with open(out, "rb") as f:
            data = f.read()
        return "data:image/jpeg;base64," + base64.b64encode(data).decode()
    except Exception:
        return None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def download_video(url: str, out_dir: str, name: str, proxy: str | None = None) -> tuple[str, dict]:
    """Tải video (Reel Facebook, TikTok, YouTube…) bằng yt-dlp. Trả về (đường dẫn mp4, info)."""
    import yt_dlp
    os.makedirs(out_dir, exist_ok=True)
    opts = {"outtmpl": os.path.join(out_dir, name + ".%(ext)s"), "noplaylist": True, "quiet": True,
            "no_warnings": True, "format": "b[ext=mp4][height<=1280]/b[ext=mp4]/bv*[ext=mp4]+ba[ext=m4a]/b",
            "merge_output_format": "mp4", "socket_timeout": 30, "retries": 3}
    if proxy:
        opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        path = ydl.prepare_filename(info)
    if not os.path.isfile(path):
        base = os.path.splitext(path)[0]
        path = next((base + e for e in (".mp4", ".mkv", ".webm", ".mov") if os.path.isfile(base + e)), path)
    if not os.path.isfile(path):
        raise RuntimeError("Tải xong nhưng không thấy file video")
    return path, info


def caption_of(info: dict) -> str:
    """Caption gốc đầy đủ của Reel/video (giữ xuống dòng, hashtag)."""
    txt = str(info.get("description") or info.get("title") or "").replace("\r\n", "\n").strip()
    return re.sub(r"\n{3,}", "\n\n", txt)[:5000]


def fetch_caption(url: str, proxy: str | None = None) -> str:
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True, "socket_timeout": 30}
    if proxy:
        opts["proxy"] = proxy
    with yt_dlp.YoutubeDL(opts) as ydl:
        return caption_of(ydl.extract_info(url, download=False) or {})


def probe_video(path: str) -> dict:
    probe = shutil.which("ffprobe")
    if not probe:
        raise RuntimeError("Không tìm thấy ffprobe (cần cùng bộ với ffmpeg) — cài ffmpeg rồi khởi động lại tool")
    r = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration,size", "-of", "json", path],
                       capture_output=True, text=True, timeout=60)
    d = json.loads(r.stdout or "{}")
    st = (d.get("streams") or [{}])[0]
    fm = d.get("format") or {}
    return {"width": int(st.get("width") or 0), "height": int(st.get("height") or 0),
            "duration": float(fm.get("duration") or 0), "size": int(fm.get("size") or 0)}


def make_reference(src: str, out: str, max_seconds: int = 60) -> str:
    """Bản tham chiếu gọn cho Muse: ≤ max_seconds, cạnh ngắn ≤ 720, mp4 H.264 — để vừa giới hạn 40 MB/120 giây."""
    ff = ffmpeg_bin()
    if not ff:
        raise RuntimeError("Không tìm thấy ffmpeg để xử lý video tham chiếu")
    for crf in (28, 34):
        subprocess.run([ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-t", str(max_seconds),
                        "-vf", "scale='if(gt(iw,ih),-2,min(720,iw))':'if(gt(iw,ih),min(720,ih),-2)'",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-c:a", "aac", "-b:a", "96k",
                        "-movflags", "+faststart", out], check=True, capture_output=True, timeout=600)
        if os.path.getsize(out) < 30 * 1024 * 1024:
            return out
    raise RuntimeError("Video tham chiếu vẫn quá nặng sau khi nén")


def frame_at(path: str, t: float) -> str | None:
    ff = ffmpeg_bin()
    out = f"{path}.{int(t * 1000)}.jpg"
    try:
        subprocess.run([ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", path,
                        "-frames:v", "1", "-q:v", "3", out], check=True, capture_output=True, timeout=60)
        with open(out, "rb") as f:
            return "data:image/jpeg;base64," + base64.b64encode(f.read()).decode()
    except Exception:
        return None
    finally:
        try:
            os.remove(out)
        except OSError:
            pass


def file_dataurl(path: str, mime: str) -> str:
    with open(path, "rb") as f:
        return f"data:{mime};base64," + base64.b64encode(f.read()).decode()


def has_audio(path: str) -> bool:
    probe = shutil.which("ffprobe")
    if not probe:
        return False
    try:
        r = subprocess.run([probe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30)
        return bool(r.stdout.strip())
    except Exception:
        return False


def concat_clips(paths: list[str], out_path: str, total_seconds: int, vertical: bool) -> None:
    ff = ffmpeg_bin()
    if not ff:
        raise RuntimeError("Không tìm thấy ffmpeg để ghép video")
    w, h = (720, 1280) if vertical else (1280, 720)
    audio = all(has_audio(p) for p in paths)
    args = [ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    for p in paths:
        args += ["-i", p]
    chains, labels = [], ""
    for i in range(len(paths)):
        chains.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                      f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{i}]")
        labels += f"[v{i}]" + (f"[{i}:a]" if audio else "")
    chains.append(f"{labels}concat=n={len(paths)}:v=1:a={1 if audio else 0}[v]" + ("[a]" if audio else ""))
    args += ["-filter_complex", ";".join(chains), "-map", "[v]"]
    if audio:
        args += ["-map", "[a]", "-c:a", "aac", "-b:a", "128k"]
    args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-t", str(total_seconds),
             "-movflags", "+faststart", out_path]
    r = subprocess.run(args, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError("Ghép video lỗi: " + (r.stderr or "")[-300:])


# ------------------------------------------------------------------ jobs
DEFAULT_REMAKE_BASE_PROMPT = (
    "Remake a NEW original video closely inspired by the attached reference video: keep the same story "
    "beat, setting, characters' look, art style, colour grading, camera movement and pacing, but generate "
    "fresh footage — do not copy frames. No text overlays, subtitles, logos or watermarks. ")


class Studio:
    def __init__(self, data_dir: str, media_dir: str, api_base: Callable[[], str],
                 api_key: Callable[[], str], media_url: Callable[[str], str]):
        self.data_dir = data_dir
        self.media_dir = media_dir
        self.stories_dir = os.path.join(data_dir, "stories")
        os.makedirs(self.stories_dir, exist_ok=True)
        self.jobs_file = os.path.join(data_dir, "studio_jobs.json")
        self.api_base, self.api_key, self.media_url = api_base, api_key, media_url
        self.lock = threading.Lock()
        self.sem = threading.Semaphore(2)   # tối đa 2 link xử lý cùng lúc
        self.jobs: dict[str, dict] = {}
        self._load()
        threading.Thread(target=self._backfill_captions, daemon=True).start()

    # ---- persistence
    def _load(self):
        try:
            with open(self.jobs_file, encoding="utf-8") as f:
                for j in json.load(f):
                    if j.get("status") in ("queued", "running"):
                        j.update(status="failed", error="Tool bị tắt khi đang chạy — bấm Chạy lại")
                    self.jobs[j["id"]] = j
        except Exception:
            pass

    def _backfill_captions(self):
        """Việc làm lại tạo trước khi có ô caption: lấy caption đầy đủ về một lần."""
        for jid, j in list(self.jobs.items()):
            if "remake" not in self.parts_of(j) or j.get("caption") is not None or not j.get("url"):
                continue
            try:
                cap = fetch_caption(j["url"], normalize_proxy((j.get("opts") or {}).get("proxy")))
            except Exception:  # noqa: BLE001
                cap = j.get("source_desc") or ""
            self.update(jid, caption=cap)

    def _save(self):
        with self.lock:
            items = sorted(self.jobs.values(), key=lambda j: j["created_at"])[-300:]
            tmp = self.jobs_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False)
            os.replace(tmp, self.jobs_file)

    def update(self, jid: str, **kw):
        with self.lock:
            j = self.jobs[jid]
            if kw.get("result"):                       # gộp kết quả các phần (story/video/ảnh)
                kw["result"] = {**(j.get("result") or {}), **kw["result"]}
            rng = j.get("prange")
            if rng and "progress" in kw and not kw.pop("raw", False):   # tiến độ trong phần đang chạy
                kw["progress"] = int(rng[0] + (rng[1] - rng[0]) * max(0, min(100, kw["progress"])) / 100)
            kw.pop("raw", None)
            j.update(kw, updated_at=int(time.time()))
        self._save()

    @staticmethod
    def parts_of(j: dict) -> list[str]:
        return j.get("parts") or [j.get("kind", "story")]

    @staticmethod
    def sub(j: dict, part: str) -> dict:
        """Tuỳ chọn của từng phần; job cũ lưu phẳng trong opts."""
        o = j.get("opts") or {}
        return o.get(part) if isinstance(o.get(part), dict) else o

    def log(self, jid: str, msg: str):
        with self.lock:
            j = self.jobs[jid]
            j.setdefault("logs", []).append(f"[{time.strftime('%H:%M:%S')}] {msg}")
            j["logs"] = j["logs"][-60:]
            j["step"] = msg
        self._save()

    # ---- muse calls (qua chính API của server)
    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key()}", "Content-Type": "application/json"}

    def chat(self, prompt: str, timeout: int = 600, retries: int = 1) -> str:
        last = None
        for attempt in range(retries + 1):
            try:
                r = requests.post(self.api_base() + "/v1/chat/completions", headers=self._headers(), timeout=timeout + 60,
                                  json={"model": "muse-spark", "timeout": timeout,
                                        "messages": [{"role": "user", "content": prompt}]})
                if r.status_code != 200:
                    raise RuntimeError(f"Muse chat HTTP {r.status_code}: {r.text[:200]}")
                content = r.json()["choices"][0]["message"]["content"] or ""
                if not content.strip():
                    raise RuntimeError("Muse trả lời rỗng")
                return content
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(3)
        raise RuntimeError(str(last))

    def video(self, jid: str, prompt: str, aspect: str, duration: int, images: list[str],
              videos: list[str] | None = None) -> dict:
        body = {"model": "muse-video", "prompt": prompt, "aspect_ratio": aspect, "duration": duration}
        if images:
            body["images"] = images
        if videos:
            body["videos"] = videos
        r = requests.post(self.api_base() + "/v1/videos", headers=self._headers(), json=body, timeout=120)
        if r.status_code != 200:
            raise RuntimeError(f"Tạo task video lỗi HTTP {r.status_code}: {r.text[:200]}")
        tid = r.json()["task_id"]
        t0 = time.time()
        while time.time() - t0 < 2400:
            time.sleep(6)
            s = requests.get(self.api_base() + "/v1/videos/" + tid, headers=self._headers(), timeout=30).json()
            if s.get("status") == "completed":
                return s
            if s.get("status") == "failed":
                raise RuntimeError(s.get("error") or "Muse tạo video thất bại")
            self.update(jid, sub_progress=int(s.get("progress") or 0))
        raise RuntimeError("Chờ video quá 40 phút")

    def image(self, jid: str, prompt: str, aspect: str, images: list[str]) -> dict:
        body = {"model": "muse-image", "prompt": prompt, "images": images}
        if aspect:      # để trống: tỉ lệ do prompt quyết định
            body["aspect_ratio"] = aspect
        r = requests.post(self.api_base() + "/v1/images/tasks", headers=self._headers(), json=body, timeout=120)
        if r.status_code not in (200, 201, 202):   # server trả 202 = đã nhận, đang xếp hàng
            raise RuntimeError(f"Tạo task ảnh lỗi HTTP {r.status_code}: {r.text[:200]}")
        tid = r.json().get("task_id") or r.json().get("id")
        t0 = time.time()
        while time.time() - t0 < 1500:
            time.sleep(5)
            s = requests.get(self.api_base() + "/v1/images/tasks/" + tid, headers=self._headers(), timeout=30).json()
            if s.get("status") in ("completed", "succeeded"):
                return s
            if s.get("status") == "failed":
                raise RuntimeError(s.get("error") or "Muse tạo ảnh thất bại")
        raise RuntimeError("Chờ ảnh quá 25 phút")

    # ---- public API
    def create(self, parts: list[str], url: str, opts: dict) -> dict:
        if parts == ["remake"]:
            if not re.match(r"^https?://\S+$", url.strip()):
                raise ValueError(f"Link không hợp lệ: {url[:80]}")
            vid = None
        else:
            vid = youtube_id(url)
        jid = "st_" + uuid.uuid4().hex[:12]
        job = {"id": jid, "kind": "+".join(parts), "parts": parts, "done_parts": [], "url": url.strip(),
               "video_id": vid, "opts": opts,
               "status": "queued", "progress": 0, "step": "Đang chờ", "created_at": int(time.time()),
               "updated_at": int(time.time()), "logs": [], "result": {}}
        with self.lock:
            self.jobs[jid] = job
        self._save()
        threading.Thread(target=self._run, args=(jid,), daemon=True).start()
        return job

    def retry(self, jid: str) -> dict:
        j = self.jobs.get(jid)
        if not j:
            raise KeyError(jid)
        if j["status"] in ("queued", "running"):
            return j
        if j["status"] == "completed" or not j.get("parts"):
            # làm lại toàn bộ
            with self.lock:
                j["result"] = {}
            self.update(jid, done_parts=[])
        # lỗi một phần: chỉ chạy lại các phần chưa xong, giữ kết quả phần đã xong
        self.update(jid, status="queued", progress=0, raw=True, error="", part_errors={}, step="Đang chờ", logs=[])
        threading.Thread(target=self._run, args=(jid,), daemon=True).start()
        return self.jobs[jid]

    PART_NAMES = {"story": "Story", "video": "Video", "image": "Ảnh", "remake": "Làm lại video"}
    PART_WEIGHT = {"story": 6, "video": 4, "image": 2, "remake": 5}

    def _run(self, jid: str):
        with self.sem:
            j = self.jobs[jid]
            self._src_cache = getattr(self, "_src_cache", {})
            self.update(jid, status="running", started_at=int(time.time()))
            todo = [p for p in self.parts_of(j) if p not in (j.get("done_parts") or [])]
            total_w = sum(self.PART_WEIGHT[p] for p in todo) or 1
            start, errors = 0.0, {}
            for p in todo:
                w = 100 * self.PART_WEIGHT[p] / total_w
                with self.lock:
                    j["prange"] = (int(start), int(start + w))
                try:
                    if len(self.parts_of(j)) > 1:
                        self.log(jid, f"── Bắt đầu phần {self.PART_NAMES[p]} ──")
                    {"story": self._story, "video": self._video, "image": self._image,
                     "remake": self._remake}[p](jid)
                    self.update(jid, done_parts=(j.get("done_parts") or []) + [p])
                except Exception as exc:  # noqa: BLE001
                    errors[p] = str(exc)[:400]
                    self.log(jid, f"❌ {self.PART_NAMES[p]}: {str(exc)[:300]}")
                start += w
            with self.lock:
                j.pop("prange", None)
            self._src_cache.pop(jid, None)
            self._src_cache.pop(jid + ":thumb", None)
            if errors:
                msg = " · ".join(f"{self.PART_NAMES[p]}: {e}" for p, e in errors.items())
                self.update(jid, status="failed", error=msg[:600], part_errors=errors, finished_at=int(time.time()))
            else:
                self.update(jid, status="completed", progress=100, raw=True, finished_at=int(time.time()))
                self.log(jid, "✅ Hoàn tất")

    def _source(self, jid: str, max_chars: int) -> tuple[str, str]:
        """Lấy tiêu đề + transcript một lần cho cả job (các phần dùng chung), cắt theo max_chars của từng phần."""
        cache = getattr(self, "_src_cache", {})
        j = self.jobs[jid]
        if jid not in cache:
            need = max(int(self.sub(j, p).get("max_chars") or 0) for p in self.parts_of(j)) or max_chars
            cache[jid] = self._fetch_source(jid, max(need, max_chars))
            self._src_cache = cache
        title, transcript = cache[jid]
        if max_chars and len(transcript) > max_chars:
            cut = transcript[:max_chars]
            sp = cut.rfind(" ")
            transcript = cut[:sp] if sp > max_chars * 0.8 else cut
        return title, transcript

    def _thumb(self, jid: str) -> str | None:
        cache = getattr(self, "_src_cache", {})
        key = jid + ":thumb"
        if key not in cache:
            j = self.jobs[jid]
            cache[key] = youtube_thumbnail(j["video_id"], normalize_proxy((j.get("opts") or {}).get("proxy")))
            self._src_cache = cache
        return cache[key]

    def _fetch_source(self, jid: str, max_chars: int) -> tuple[str, str]:
        j = self.jobs[jid]
        proxy = normalize_proxy(j["opts"].get("proxy"))
        self.log(jid, "Lấy tiêu đề & transcript YouTube" + (f" qua proxy {mask_proxy(proxy)}…" if proxy else " (kết nối thẳng)…"))
        title = youtube_title(j["video_id"], proxy)
        transcript, lang, last = "", "", None
        for attempt in range(3 if proxy else 1):
            try:
                transcript, lang = youtube_transcript(j["video_id"], max_chars, proxy)
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
                name = type(exc).__name__
                if name in ("TranscriptsDisabled", "NoTranscriptFound", "VideoUnavailable"):
                    break
                if proxy:
                    self.log(jid, f"Lấy phụ đề lỗi ({name}), thử lại qua proxy (lần {attempt + 2})…")
                    time.sleep(2)
        if not transcript:
            name = type(last).__name__ if last else "?"
            hint = {"TranscriptsDisabled": "video tắt phụ đề", "NoTranscriptFound": "video không có phụ đề",
                    "VideoUnavailable": "video không xem được", "RequestBlocked": "YouTube chặn IP — dùng proxy xoay",
                    "IpBlocked": "YouTube chặn IP — dùng proxy xoay"}.get(name, "kiểm tra link/proxy")
            raise RuntimeError(f"Không lấy được transcript ({name}: {hint})") from last
        if len(transcript) < 50:
            raise RuntimeError("Transcript quá ngắn hoặc trống")
        self.update(jid, title=title, transcript_chars=len(transcript), transcript_lang=lang)
        self.log(jid, f"Transcript {len(transcript):,} ký tự ({lang})")
        return title, transcript

    # ---- story
    def _story(self, jid: str):
        o = self.sub(self.jobs[jid], "story")
        min_w, max_w = int(o.get("min_words", 5000)), int(o.get("max_words", 10000))
        if max_w < min_w:
            max_w = min_w
        target = (min_w + max_w) // 2
        title, transcript = self._source(jid, int(o.get("max_chars", 15000)))
        extra = (o.get("prompt") or "").strip()
        per_ch = 1100
        n_ch = max(3, min(14, math.ceil(target / per_ch)))
        self.update(jid, progress=5)
        self.log(jid, f"Muse lập dàn ý {n_ch} chương…")
        outline_prompt = (
            "You are a professional fiction writer. Based on the YouTube transcript below, plan an original, "
            f"engaging long-form STORY in ENGLISH of about {target} words, split into exactly {n_ch} chapters.\n"
            + (f"Extra requirements from the user: {extra}\n" if extra else "")
            + "Return ONLY JSON, no commentary, in this shape:\n"
            '{"title": "...", "chapters": [{"title": "...", "summary": "3-4 sentences of what happens"}]}\n\n'
            f"VIDEO TITLE: {title}\nTRANSCRIPT:\n{transcript}")
        outline = None
        for _ in range(2):
            try:
                outline = extract_json(self.chat(outline_prompt))
                if isinstance(outline, dict) and outline.get("chapters"):
                    break
            except Exception:  # noqa: BLE001
                outline = None
        if not outline or not outline.get("chapters"):
            raise RuntimeError("Muse không lập được dàn ý (JSON lỗi)")
        chapters = outline["chapters"][:n_ch]
        story_title = str(outline.get("title") or title or "Untitled Story").strip()
        outline_txt = "\n".join(f"{i + 1}. {c.get('title', '')}: {c.get('summary', '')}" for i, c in enumerate(chapters))
        self.update(jid, result={"title": story_title, "outline": outline_txt, "words": 0})

        body: list[str] = []
        total = 0
        context_src = transcript[:6000]
        for i, ch in enumerate(chapters):
            remaining_ch = len(chapters) - i
            budget = (max_w if total >= target else target) - total
            want = max(350, min(1600, budget // max(1, remaining_ch)))
            is_last = i == len(chapters) - 1
            self.log(jid, f"Viết chương {i + 1}/{len(chapters)} (~{want} từ)…")
            prev_tail = body[-1][-1500:] if body else "(this is the first chapter)"
            prompt = (
                f"You are writing the novel \"{story_title}\" in ENGLISH.\n"
                + (f"User requirements: {extra}\n" if extra else "")
                + f"FULL OUTLINE:\n{outline_txt}\n\n"
                f"END OF THE PREVIOUS CHAPTER:\n{prev_tail}\n\n"
                f"Now write CHAPTER {i + 1}: \"{ch.get('title', '')}\" — {ch.get('summary', '')}\n"
                + ("This is the FINAL chapter: bring every thread to a satisfying, complete ending.\n" if is_last else "")
                + f"Write about {want} words of vivid narrative prose with dialogue. Continue seamlessly from the previous "
                "chapter. Do NOT write a heading, do NOT summarise, do NOT add notes or commentary — output only the "
                "chapter text.\n\nSource material (YouTube transcript excerpt, for facts and inspiration):\n"
                + context_src)
            text = clean_story_text(self.chat(prompt))
            if word_count(text) < 150:
                text = clean_story_text(self.chat(prompt))
            body.append(f"Chapter {i + 1}: {ch.get('title', '')}\n\n{text}")
            total = sum(word_count(b) for b in body)
            self.update(jid, progress=5 + int(90 * (i + 1) / len(chapters)),
                        result={**self.jobs[jid]["result"], "words": total})
        extra_rounds = 0
        while total < min_w and extra_rounds < 4:
            extra_rounds += 1
            self.log(jid, f"Mới {total:,} từ < {min_w:,} — viết thêm chương…")
            prompt = (
                f"You are writing the novel \"{story_title}\" in ENGLISH.\nOUTLINE:\n{outline_txt}\n\n"
                f"END OF THE STORY SO FAR:\n{body[-1][-1500:]}\n\n"
                f"Write the next chapter (about {min(1600, min_w - total + 300)} words) that deepens the story and moves "
                "toward a satisfying ending. Output only the chapter text, no heading, no commentary.")
            text = clean_story_text(self.chat(prompt))
            body.append(f"Chapter {len(body) + 1}\n\n{text}")
            total = sum(word_count(b) for b in body)

        story = f"{story_title}\n\n" + "\n\n\n".join(body) + "\n"
        fname = f"{time.strftime('%Y%m%d-%H%M%S')}_{slugify(story_title)}.txt"
        with open(os.path.join(self.stories_dir, fname), "w", encoding="utf-8") as f:
            f.write(story)
        self.update(jid, result={"title": story_title, "outline": outline_txt, "words": total,
                                 "file": fname, "chapters": len(body)})
        self.log(jid, f"Đã lưu {fname} — {total:,} từ")

    # ---- video
    def _video(self, jid: str):
        j = self.jobs[jid]
        o = self.sub(j, "video")
        total = int(o.get("seconds", 15))
        plan = clip_plan(total)
        aspect = "16:9" if o.get("aspect") == "16:9" else "9:16"
        title, transcript = self._source(jid, int(o.get("max_chars", 3000)))
        thumb = self._thumb(jid) if o.get("use_thumb", True) else None
        self.log(jid, "Đã lấy thumbnail làm ảnh tham chiếu" if thumb else "Không dùng/không lấy được thumbnail — chỉ dựa transcript")
        user_prompt = (o.get("prompt") or "").strip()
        n = len(plan)
        self.update(jid, progress=5, clip_plan=plan)
        self.log(jid, f"Muse viết {n} cảnh ({' + '.join(str(d) + 's' for d in plan)})…")
        scene_prompt = (
            "You are a director for short AI videos. Based on the YouTube transcript excerpt below"
            + (" and the attached style of its thumbnail" if thumb else "")
            + f", write {n} consecutive video scene prompt(s) in ENGLISH for a {total}-second "
            f"{'vertical 9:16' if aspect == '9:16' else 'horizontal 16:9'} video.\n"
            + (f"User instructions (highest priority): {user_prompt}\n" if user_prompt else "")
            + "Each scene prompt: 40-90 words, concrete visual description (subject, action, setting, camera movement, "
            "lighting, style). Keep the same characters, look and style across scenes so they cut together smoothly. "
            "No text overlays, no subtitles. Use ORIGINAL FICTIONAL characters only: never depict, name or imitate "
            "real people, celebrities or public figures (describe their look generically instead).\n"
            'Return ONLY JSON: {"scenes": ["scene 1 prompt", ...]}\n\n'
            f"VIDEO TITLE: {title}\nTRANSCRIPT EXCERPT:\n{transcript}")
        scenes = None
        for _ in range(2):
            try:
                data = extract_json(self.chat(scene_prompt))
                scenes = data.get("scenes") if isinstance(data, dict) else data
                if isinstance(scenes, list) and scenes:
                    break
            except Exception:  # noqa: BLE001
                scenes = None
        if not scenes:
            raise RuntimeError("Muse không viết được prompt cảnh (JSON lỗi)")
        scenes = [str(s) for s in scenes][:n]
        while len(scenes) < n:
            scenes.append(scenes[-1] + " Continue the same scene naturally.")
        self.update(jid, scenes=scenes)

        clip_files, clip_urls = [], []
        ref = thumb
        for i, (sp, dur) in enumerate(zip(scenes, plan)):
            self.log(jid, f"Tạo clip {i + 1}/{n} ({dur}s)…")
            prompt = sp if i == 0 else ("Continue directly from the attached frame (the last frame of the previous "
                                        "shot), same characters and style. " + sp)
            try:
                res = self.video(jid, prompt, aspect, dur, [ref] if ref else [])
            except RuntimeError as exc:
                refused = "không tạo ra media" in str(exc)
                if not (refused and ref):
                    if refused:
                        raise RuntimeError("Muse từ chối tạo clip (chỉ trả lời chữ, không ra video) — thử viết prompt "
                                           "khác, tránh người thật/nội dung nhạy cảm") from exc
                    raise
                self.log(jid, "Muse từ chối khi kèm ảnh tham chiếu (thường do ảnh có người thật) — thử lại không kèm ảnh…")
                ref = None
                res = self.video(jid, "Original fictional characters only. " + prompt, aspect, dur, [])
            fname = (res.get("result") or {}).get("filename")
            url = res.get("url") or (res.get("video") or {}).get("url")
            if not fname:
                raise RuntimeError("Không lấy được file clip")
            path = os.path.join(self.media_dir, fname)
            clip_files.append(path)
            clip_urls.append(url)
            self.update(jid, progress=10 + int(80 * (i + 1) / n), result={"clips": clip_urls})
            if i + 1 < n:
                ref = last_frame_dataurl(path) or thumb

        if n == 1:
            final_name = os.path.basename(clip_files[0])
        else:
            self.log(jid, f"Ghép {n} clip thành video {total}s…")
            final_name = f"yt_{j['video_id']}_{time.strftime('%Y%m%d-%H%M%S')}_{total}s.mp4"
            concat_clips(clip_files, os.path.join(self.media_dir, final_name), total, aspect == "9:16")
        self.update(jid, result={"clips": clip_urls, "video": self.media_url(final_name), "filename": final_name})

    # ---- ảnh từ thumbnail
    DEFAULT_IMAGE_PROMPT = (
        "Hãy mở rộng (outpaint) khung hình ảnh này sang tỷ lệ dọc 4:5 bằng cách tạo thêm nội dung bối cảnh phía "
        "trên và phía dưới khớp tự nhiên với ảnh gốc (ánh sáng, phong cách, không gian). Giữ nguyên toàn bộ cảnh "
        "gốc ở giữa, tuyệt đối không crop, không làm mờ viền, không thay đổi nhân vật. Nếu ảnh gốc có chữ, logo "
        "hay watermark thì xóa chúng đi.")

    # ---- làm lại từ video (Reel Facebook, TikTok, YouTube…)
    def _remake(self, jid: str):
        j = self.jobs[jid]
        o = self.sub(j, "remake")
        proxy = normalize_proxy((j.get("opts") or {}).get("proxy"))
        src_dir = os.path.join(self.data_dir, "remake_src")
        src = os.path.join(src_dir, jid + ".mp4")
        if not os.path.isfile(src):
            self.log(jid, "Tải video gốc" + (f" qua proxy {mask_proxy(proxy)}…" if proxy else "…"))
            try:
                path, info = download_video(j["url"], src_dir, jid, proxy)
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                hint = ("video riêng tư / cần đăng nhập" if re.search(r"login|private|cookies|authenticat", msg, re.I)
                        else "kiểm tra link, thử điền proxy")
                raise RuntimeError(f"Không tải được video ({hint}): {msg[-200:]}") from exc
            if path != src:
                os.replace(path, src)
            cap = caption_of(info)
            desc = re.sub(r"\s+", " ", cap).strip()
            self.update(jid, title=(desc or str(info.get("title") or ""))[:140], source_desc=desc[:600], caption=cap)
        meta = probe_video(src)
        self.update(jid, source={"duration": round(meta["duration"], 1), "width": meta["width"], "height": meta["height"]})
        self.log(jid, f"Video gốc {meta['duration']:.1f}s · {meta['width']}×{meta['height']}")
        self.update(jid, progress=8)

        ref = os.path.join(src_dir, jid + ".ref.mp4")
        if not os.path.isfile(ref):
            make_reference(src, ref)
        ref_url = file_dataurl(ref, "video/mp4")
        frames = []
        if o.get("use_frames", True) and meta["duration"] > 0:
            d = min(meta["duration"], 60)
            frames = [f for f in (frame_at(src, d * k) for k in (0.1, 0.5, 0.9)) if f]
            self.log(jid, f"Trích {len(frames)} khung hình chính làm ảnh tham chiếu")

        total = int(o.get("seconds", 15))
        plan = clip_plan(total)
        aspect = o.get("aspect") or "auto"
        if aspect not in ("9:16", "16:9"):
            aspect = "16:9" if meta["width"] > meta["height"] else "9:16"
        n = len(plan)
        user_prompt = (o.get("prompt") or "").strip()
        desc = (self.jobs[jid].get("source_desc") or "")[:400]
        base_prompt = (o.get("base_prompt") or "").strip() or DEFAULT_REMAKE_BASE_PROMPT
        if not base_prompt.endswith(" "):
            base_prompt += " "
        base = (base_prompt
                + (f"Reference caption: {desc}. " if desc else "")
                + (f"User changes (highest priority): {user_prompt}. " if user_prompt else ""))
        self.update(jid, clip_plan=plan, scenes=[base])
        clip_files, clip_urls = [], []
        last = None
        for i, dur in enumerate(plan):
            part_txt = ("" if n == 1 else
                        f"This is part {i + 1} of {n}: recreate the {('first', 'second', 'third')[min(i, 2)]} "
                        f"{'half' if n == 2 else 'part'} of the reference video"
                        + (", continuing directly from the attached last frame of the previous shot." if i else ".") + " ")
            prompt = base + part_txt
            images = ([last] if last else frames[:2] if i == 0 else frames[1:])
            self.log(jid, f"Muse tạo clip {i + 1}/{n} ({dur}s) theo video gốc…")
            try:
                res = self.video(jid, prompt, aspect, dur, images, [ref_url])
            except RuntimeError as exc:
                if "không tạo ra media" not in str(exc):
                    raise
                self.log(jid, "Muse từ chối — thử lại chỉ với video tham chiếu, nhân vật hư cấu…")
                try:
                    res = self.video(jid, "Original fictional characters only. " + prompt, aspect, dur, [], [ref_url])
                except RuntimeError as exc2:
                    if "không tạo ra media" in str(exc2):
                        raise RuntimeError("Muse từ chối làm lại video này (thường do có người thật/nội dung nhạy cảm)") from exc2
                    raise
            fname = (res.get("result") or {}).get("filename")
            url = res.get("url") or (res.get("video") or {}).get("url")
            if not fname:
                raise RuntimeError("Không lấy được file clip")
            path = os.path.join(self.media_dir, fname)
            clip_files.append(path)
            clip_urls.append(url)
            self.update(jid, progress=15 + int(80 * (i + 1) / n), result={"clips": clip_urls})
            if i + 1 < n:
                last = last_frame_dataurl(path)
        if n == 1:
            final_name = os.path.basename(clip_files[0])
        else:
            self.log(jid, f"Ghép {n} clip thành video {total}s…")
            final_name = f"remake_{jid}_{time.strftime('%Y%m%d-%H%M%S')}_{total}s.mp4"
            concat_clips(clip_files, os.path.join(self.media_dir, final_name), total, aspect == "9:16")
        self.update(jid, result={"clips": clip_urls, "video": self.media_url(final_name), "filename": final_name,
                                 "aspect": aspect})
        self.log(jid, "Đã tạo " + final_name)

    def _image(self, jid: str):
        j = self.jobs[jid]
        o = self.sub(j, "image")
        prompt = (o.get("prompt") or "").strip() or self.DEFAULT_IMAGE_PROMPT
        if "title" not in j:
            self.update(jid, title=youtube_title(j["video_id"], normalize_proxy((j.get("opts") or {}).get("proxy"))))
        self.log(jid, "Lấy thumbnail YouTube…")
        thumb = self._thumb(jid)
        if not thumb:
            raise RuntimeError("Không lấy được thumbnail của video (thử điền proxy xoay)")
        self.update(jid, progress=10)
        self.log(jid, "Muse đang tạo ảnh từ thumbnail theo prompt…")
        res = self.image(jid, prompt, "", [thumb])
        item = (res.get("data") or [{}])[0]
        url = item.get("url")
        fname = (res.get("result") or {}).get("filename") or (url or "").rsplit("/", 1)[-1]
        if not url:
            raise RuntimeError("Muse không trả về ảnh (có thể từ chối vì ảnh có người thật/nội dung nhạy cảm)")
        self.update(jid, progress=100, result={"image": url, "image_filename": fname})
        self.log(jid, "Đã tạo ảnh " + fname)

    def delete_files(self, j: dict) -> int:
        """Xoá các file job đã tạo: story .txt, video/ảnh/clip trong media, video gốc tải về (remake)."""
        r = j.get("result") or {}
        targets = []
        if r.get("file"):
            targets.append((self.stories_dir, r["file"]))
        for u in [r.get("video"), r.get("image"), *(r.get("clips") or [])]:
            if isinstance(u, str) and u:
                targets.append((self.media_dir, u.rstrip("/").split("/")[-1].split("?")[0]))
        src_dir = os.path.join(self.data_dir, "remake_src")
        for ext in (".mp4", ".ref.mp4"):
            targets.append((src_dir, j["id"] + ext))
        n = 0
        for base, name in targets:
            if not name or name in (".", "..") or "/" in name or "\\" in name:
                continue
            path = os.path.join(base, name)
            if os.path.dirname(os.path.abspath(path)) != os.path.abspath(base):
                continue
            try:
                if os.path.isfile(path):
                    os.remove(path)
                    n += 1
            except OSError:
                pass
        return n

    def public(self, j: dict) -> dict:
        opts = dict(j.get("opts") or {})
        if opts.get("proxy"):
            try:
                opts["proxy"] = mask_proxy(normalize_proxy(opts["proxy"]))
            except ValueError:
                opts["proxy"] = "(sai dạng)"
        return {k: v for k, v in j.items() if k != "opts"} | {"opts": opts}


def make_router(studio: Studio, auth_dep, base_dir: str) -> APIRouter:
    r = APIRouter()

    @r.get("/studio", response_class=HTMLResponse)
    def studio_page():
        p = os.path.join(base_dir, "studio.html")
        if not os.path.isfile(p):
            raise HTTPException(404, "Thiếu studio.html")
        with open(p, encoding="utf-8") as f:
            return HTMLResponse(f.read(), headers={"Cache-Control": "no-store"})

    @r.post("/studio/jobs")
    def create_jobs(payload: dict = Body(...), _=Depends(auth_dep)):
        parts = payload.get("parts") or ([payload["kind"]] if payload.get("kind") else [])
        parts = ["remake"] if "remake" in parts else [p for p in ("story", "video", "image") if p in parts]
        if not parts:
            raise HTTPException(400, "Chọn ít nhất 1 việc: Story, Video hoặc Ảnh")
        urls = [u.strip() for u in str(payload.get("urls") or "").splitlines() if u.strip()]
        if not urls:
            raise HTTPException(400, "Chưa nhập link YouTube")
        opts = payload.get("opts") or {}
        try:
            normalize_proxy(opts.get("proxy"))
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        created, errors = [], []
        for u in urls[:50]:
            try:
                created.append(studio.public(studio.create(parts, u, opts)))
            except ValueError as exc:
                errors.append(str(exc))
        return {"jobs": created, "errors": errors}

    @r.get("/studio/jobs")
    def list_jobs(_=Depends(auth_dep)):
        items = sorted(studio.jobs.values(), key=lambda j: j["created_at"], reverse=True)[:200]
        return {"jobs": [studio.public(j) for j in items], "ffmpeg": bool(ffmpeg_bin())}

    @r.post("/studio/jobs/{jid}/retry")
    def retry_job(jid: str, _=Depends(auth_dep)):
        try:
            return studio.public(studio.retry(jid))
        except KeyError:
            raise HTTPException(404, "Không có job này")

    @r.delete("/studio/jobs/{jid}")
    def delete_job(jid: str, _=Depends(auth_dep)):
        j = studio.jobs.get(jid)
        if not j:
            raise HTTPException(404, "Không có job này")
        if j["status"] in ("queued", "running"):
            raise HTTPException(409, "Job đang chạy, chưa xoá được")
        removed = studio.delete_files(j)
        with studio.lock:
            studio.jobs.pop(jid, None)
        studio._save()
        return {"ok": True, "removed": removed}

    @r.get("/studio/stories/{name}")
    def get_story(name: str, download: int = 0, _=Depends(auth_dep)):
        if "/" in name or "\\" in name or ".." in name or not name.endswith(".txt"):
            raise HTTPException(400, "Tên file không hợp lệ")
        p = os.path.join(studio.stories_dir, name)
        if not os.path.isfile(p):
            raise HTTPException(404, "Không có file")
        if download:
            return FileResponse(p, media_type="text/plain; charset=utf-8", filename=name)
        with open(p, encoding="utf-8") as f:
            return {"name": name, "text": f.read()}

    return r
