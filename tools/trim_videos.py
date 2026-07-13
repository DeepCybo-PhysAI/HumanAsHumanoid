#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import mimetypes
import shutil
import subprocess
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse


SITE_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIDEOS_ROOT = SITE_ROOT / "videos"


@dataclass(frozen=True)
class VideoPair:
    task: str
    ego: Path
    exo: Path


@dataclass(frozen=True)
class TrimJob:
    label: str
    source: Path
    output: Path
    start: float
    end: float


def discover_pairs(videos_root: Path) -> list[VideoPair]:
    root = Path(videos_root)
    pairs: list[VideoPair] = []
    if not root.exists():
        return pairs

    for task_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        ego_files = sorted(task_dir.glob("*_ego.mp4"))
        exo_files = sorted(task_dir.glob("*_exo.mp4"))
        if ego_files and exo_files:
            pairs.append(VideoPair(task=task_dir.name, ego=ego_files[0], exo=exo_files[0]))
    return pairs


def parse_time(raw: str) -> float:
    value = raw.strip()
    if not value:
        raise ValueError("time is required")

    parts = value.split(":")
    if len(parts) > 3:
        raise ValueError(f"invalid time value: {raw}")

    try:
        numbers = [float(part) for part in parts]
    except ValueError as exc:
        raise ValueError(f"invalid time value: {raw}") from exc

    if any(part < 0 for part in numbers):
        raise ValueError("time cannot be negative")

    if len(numbers) == 1:
        seconds = numbers[0]
    elif len(numbers) == 2:
        seconds = numbers[0] * 60 + numbers[1]
    else:
        seconds = numbers[0] * 3600 + numbers[1] * 60 + numbers[2]

    return seconds


def format_time(seconds: float) -> str:
    return f"{seconds:.6f}".rstrip("0").rstrip(".")


def validate_range(start: float, end: float, duration: float | None = None) -> tuple[float, float]:
    if start < 0:
        raise ValueError("start time cannot be negative")
    if end <= start:
        raise ValueError("end time must be greater than start time")
    if duration is not None and end > duration:
        raise ValueError("end time cannot exceed video duration")
    return start, end


def trimmed_output_path(source: Path, suffix: str = "_trimmed") -> Path:
    path = Path(source)
    return path.with_name(f"{path.stem}{suffix}{path.suffix}")


def ensure_output_available(output: Path) -> None:
    if Path(output).exists():
        raise FileExistsError(f"output already exists: {output}")


def video_url(path: Path, videos_root: Path) -> str:
    relative = Path(path).resolve().relative_to(Path(videos_root).resolve())
    return "/videos/" + quote(relative.as_posix())


def probe_duration(path: Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=nw=1:nk=1",
        str(path),
    ]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return float(result.stdout.strip())


def pair_to_payload(pair: VideoPair, videos_root: Path, duration_probe=probe_duration) -> dict:
    return {
        "task": pair.task,
        "ego": {
            "name": pair.ego.name,
            "url": video_url(pair.ego, videos_root),
            "duration": duration_probe(pair.ego),
        },
        "exo": {
            "name": pair.exo.name,
            "url": video_url(pair.exo, videos_root),
            "duration": duration_probe(pair.exo),
        },
    }


def build_trim_jobs(
    pair: VideoPair,
    request: dict,
    durations: dict[str, float] | None = None,
) -> list[TrimJob]:
    jobs: list[TrimJob] = []
    for label, source in (("ego", pair.ego), ("exo", pair.exo)):
        values = request.get(label)
        if not isinstance(values, dict):
            raise ValueError(f"{label} trim range is required")

        start = parse_time(str(values.get("start", "")))
        end = parse_time(str(values.get("end", "")))
        duration = durations.get(label) if durations else None
        start, end = validate_range(start, end, duration)
        output = trimmed_output_path(source)
        ensure_output_available(output)
        jobs.append(TrimJob(label=label, source=source, output=output, start=start, end=end))
    return jobs


def ffmpeg_trim_command(job: TrimJob) -> list[str]:
    return [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-n",
        "-ss",
        format_time(job.start),
        "-to",
        format_time(job.end),
        "-i",
        str(job.source),
        "-c",
        "copy",
        str(job.output),
    ]


def run_trim_jobs(jobs: list[TrimJob]) -> list[dict]:
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg was not found on PATH")

    outputs: list[dict] = []
    for job in jobs:
        result = subprocess.run(ffmpeg_trim_command(job), capture_output=True, text=True)
        if result.returncode != 0:
            message = result.stderr.strip() or result.stdout.strip() or "ffmpeg failed"
            raise RuntimeError(f"{job.label}: {message}")
        outputs.append(
            {
                "label": job.label,
                "output": str(job.output),
                "name": job.output.name,
                "start": job.start,
                "end": job.end,
            }
        )
    return outputs


def payload_for_pairs(videos_root: Path) -> list[dict]:
    return [pair_to_payload(pair, videos_root) for pair in discover_pairs(videos_root)]


def find_pair(task: str, videos_root: Path) -> VideoPair:
    for pair in discover_pairs(videos_root):
        if pair.task == task:
            return pair
    raise ValueError(f"unknown task: {task}")


APP_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ego / Exo Trim</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f7f7f4;
      --panel: #ffffff;
      --ink: #202322;
      --muted: #66706b;
      --line: #d9ded8;
      --accent: #196b5f;
      --accent-2: #a33b2f;
      --field: #fbfcfb;
    }

    * {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font: 14px/1.45 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }

    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 18px 24px;
      border-bottom: 1px solid var(--line);
      background: #fff;
    }

    h1 {
      margin: 0;
      font-size: 20px;
      font-weight: 700;
      letter-spacing: 0;
    }

    main {
      display: grid;
      gap: 16px;
      padding: 18px 24px 24px;
    }

    .toolbar,
    .status,
    .trimbar,
    .pane {
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel);
    }

    .toolbar,
    .trimbar {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding: 12px;
    }

    label {
      display: grid;
      gap: 4px;
      color: var(--muted);
      font-size: 12px;
      font-weight: 650;
    }

    select,
    input {
      min-height: 36px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: var(--field);
      color: var(--ink);
      font: inherit;
      padding: 6px 9px;
    }

    select {
      min-width: 220px;
    }

    input {
      width: 110px;
    }

    button {
      min-height: 36px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fff;
      color: var(--ink);
      cursor: pointer;
      font: inherit;
      font-weight: 650;
      padding: 7px 11px;
    }

    button.primary {
      border-color: var(--accent);
      background: var(--accent);
      color: #fff;
    }

    button.danger {
      border-color: var(--accent-2);
      color: var(--accent-2);
    }

    button:disabled {
      cursor: not-allowed;
      opacity: 0.55;
    }

    .videos {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
      align-items: start;
    }

    .pane {
      display: grid;
      gap: 12px;
      padding: 12px;
    }

    .pane h2 {
      margin: 0;
      font-size: 15px;
      letter-spacing: 0;
    }

    video {
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #101413;
      border-radius: 6px;
      display: block;
    }

    .fields,
    .field-buttons {
      display: flex;
      flex-wrap: wrap;
      align-items: end;
      gap: 8px;
    }

    .duration {
      color: var(--muted);
      font-size: 12px;
      min-height: 18px;
    }

    .status {
      min-height: 44px;
      margin: 0;
      padding: 12px;
      white-space: pre-wrap;
      color: var(--muted);
      overflow-x: auto;
    }

    @media (max-width: 900px) {
      header,
      main {
        padding-left: 14px;
        padding-right: 14px;
      }

      .videos {
        grid-template-columns: 1fr;
      }
    }
  </style>
</head>
<body>
  <header>
    <h1>Ego / Exo Trim</h1>
    <button id="reload">Reload</button>
  </header>
  <main>
    <section class="toolbar">
      <label>Task
        <select id="task"></select>
      </label>
      <button id="playPause">Play Both</button>
      <button id="sync">Sync Exo To Ego</button>
      <button id="back">-0.1s</button>
      <button id="forward">+0.1s</button>
    </section>

    <section class="videos">
      <article class="pane" data-label="ego">
        <h2>Ego</h2>
        <video id="egoVideo" controls preload="metadata"></video>
        <div class="duration" id="egoDuration"></div>
        <div class="fields">
          <label>Start <input id="egoStart" value="0"></label>
          <label>End <input id="egoEnd"></label>
        </div>
        <div class="field-buttons">
          <button data-fill="egoStart">Set Start</button>
          <button data-fill="egoEnd">Set End</button>
        </div>
      </article>

      <article class="pane" data-label="exo">
        <h2>Exo</h2>
        <video id="exoVideo" controls preload="metadata"></video>
        <div class="duration" id="exoDuration"></div>
        <div class="fields">
          <label>Start <input id="exoStart" value="0"></label>
          <label>End <input id="exoEnd"></label>
        </div>
        <div class="field-buttons">
          <button data-fill="exoStart">Set Start</button>
          <button data-fill="exoEnd">Set End</button>
        </div>
      </article>
    </section>

    <section class="trimbar">
      <button class="primary" id="trim">Generate Trimmed Videos</button>
      <button class="danger" id="pause">Pause</button>
    </section>

    <pre class="status" id="status">Loading videos...</pre>
  </main>

  <script>
    const state = { pairs: [], current: null };
    const el = {
      task: document.querySelector("#task"),
      reload: document.querySelector("#reload"),
      playPause: document.querySelector("#playPause"),
      sync: document.querySelector("#sync"),
      back: document.querySelector("#back"),
      forward: document.querySelector("#forward"),
      trim: document.querySelector("#trim"),
      pause: document.querySelector("#pause"),
      status: document.querySelector("#status"),
      egoVideo: document.querySelector("#egoVideo"),
      exoVideo: document.querySelector("#exoVideo"),
      egoStart: document.querySelector("#egoStart"),
      egoEnd: document.querySelector("#egoEnd"),
      exoStart: document.querySelector("#exoStart"),
      exoEnd: document.querySelector("#exoEnd"),
      egoDuration: document.querySelector("#egoDuration"),
      exoDuration: document.querySelector("#exoDuration")
    };

    function setStatus(message, isError = false) {
      el.status.textContent = message;
      el.status.style.color = isError ? "#a33b2f" : "#66706b";
    }

    function fmt(seconds) {
      if (!Number.isFinite(seconds)) return "";
      return seconds.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
    }

    async function api(path, options) {
      const response = await fetch(path, options);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || response.statusText);
      return data;
    }

    async function loadPairs() {
      setStatus("Loading videos...");
      const data = await api("/api/pairs");
      state.pairs = data.pairs;
      el.task.innerHTML = "";
      for (const pair of state.pairs) {
        const option = document.createElement("option");
        option.value = pair.task;
        option.textContent = pair.task;
        el.task.appendChild(option);
      }
      if (!state.pairs.length) {
        setStatus("No ego/exo pairs found in videos/.", true);
        return;
      }
      renderCurrent(state.pairs[0].task);
    }

    function renderCurrent(task) {
      state.current = state.pairs.find(pair => pair.task === task);
      if (!state.current) return;
      el.task.value = task;
      el.egoVideo.src = state.current.ego.url;
      el.exoVideo.src = state.current.exo.url;
      el.egoStart.value = "0";
      el.exoStart.value = "0";
      el.egoEnd.value = fmt(state.current.ego.duration);
      el.exoEnd.value = fmt(state.current.exo.duration);
      el.egoDuration.textContent = `${state.current.ego.name} / ${fmt(state.current.ego.duration)}s`;
      el.exoDuration.textContent = `${state.current.exo.name} / ${fmt(state.current.exo.duration)}s`;
      setStatus(`Selected ${task}`);
    }

    function videos() {
      return [el.egoVideo, el.exoVideo];
    }

    async function playBoth() {
      await Promise.all(videos().map(video => video.play()));
      el.playPause.textContent = "Pause Both";
    }

    function pauseBoth() {
      videos().forEach(video => video.pause());
      el.playPause.textContent = "Play Both";
    }

    el.reload.addEventListener("click", () => loadPairs().catch(error => setStatus(error.message, true)));
    el.task.addEventListener("change", event => renderCurrent(event.target.value));
    el.playPause.addEventListener("click", () => {
      if (videos().some(video => video.paused)) {
        playBoth().catch(error => setStatus(error.message, true));
      } else {
        pauseBoth();
      }
    });
    el.pause.addEventListener("click", pauseBoth);
    el.sync.addEventListener("click", () => {
      el.exoVideo.currentTime = el.egoVideo.currentTime;
      setStatus(`Exo set to ${fmt(el.egoVideo.currentTime)}s`);
    });
    el.back.addEventListener("click", () => {
      videos().forEach(video => video.currentTime = Math.max(0, video.currentTime - 0.1));
    });
    el.forward.addEventListener("click", () => {
      videos().forEach(video => video.currentTime = video.currentTime + 0.1);
    });
    document.querySelectorAll("[data-fill]").forEach(button => {
      button.addEventListener("click", () => {
        const target = document.querySelector(`#${button.dataset.fill}`);
        const video = button.dataset.fill.startsWith("ego") ? el.egoVideo : el.exoVideo;
        target.value = fmt(video.currentTime);
      });
    });
    el.trim.addEventListener("click", async () => {
      if (!state.current) return;
      el.trim.disabled = true;
      setStatus("Running ffmpeg...");
      try {
        const result = await api("/api/trim", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            task: state.current.task,
            ego: { start: el.egoStart.value, end: el.egoEnd.value },
            exo: { start: el.exoStart.value, end: el.exoEnd.value }
          })
        });
        setStatus(result.outputs.map(item => `${item.label}: ${item.name}`).join("\n"));
      } catch (error) {
        setStatus(error.message, true);
      } finally {
        el.trim.disabled = false;
      }
    });

    loadPairs().catch(error => setStatus(error.message, true));
  </script>
</body>
</html>
"""


class TrimVideoHandler(BaseHTTPRequestHandler):
    videos_root = DEFAULT_VIDEOS_ROOT

    def log_message(self, format: str, *args) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(APP_HTML.encode("utf-8"))))
            self.end_headers()
            self.wfile.write(APP_HTML.encode("utf-8"))
            return
        if parsed.path == "/api/pairs":
            self.send_json({"pairs": payload_for_pairs(self.videos_root)})
            return
        if parsed.path.startswith("/videos/"):
            self.serve_video(parsed.path.removeprefix("/videos/"))
            return
        self.send_error_json(404, "not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/trim":
            self.send_error_json(404, "not found")
            return

        try:
            body = self.read_json()
            task = str(body.get("task", ""))
            pair = find_pair(task, self.videos_root)
            durations = {"ego": probe_duration(pair.ego), "exo": probe_duration(pair.exo)}
            jobs = build_trim_jobs(pair, body, durations)
            outputs = run_trim_jobs(jobs)
        except (FileExistsError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            self.send_error_json(400, str(exc))
            return

        self.send_json({"outputs": outputs})

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status)

    def serve_video(self, raw_relative: str) -> None:
        try:
            relative = unquote(raw_relative)
            path = (self.videos_root / relative).resolve()
            root = self.videos_root.resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise FileNotFoundError(relative)
        except (FileNotFoundError, ValueError):
            self.send_error_json(404, "video not found")
            return

        file_size = path.stat().st_size
        start = 0
        end = file_size - 1
        status = 200
        range_header = self.headers.get("Range")
        if range_header:
            try:
                unit, value = range_header.split("=", 1)
                if unit != "bytes":
                    raise ValueError
                start_raw, end_raw = value.split("-", 1)
                start = int(start_raw) if start_raw else 0
                end = int(end_raw) if end_raw else file_size - 1
                if start > end or end >= file_size:
                    raise ValueError
                status = 206
            except ValueError:
                self.send_error(416)
                return

        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        content_length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(content_length))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        with path.open("rb") as handle:
            handle.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = handle.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def make_handler(videos_root: Path):
    class Handler(TrimVideoHandler):
        pass

    Handler.videos_root = Path(videos_root).resolve()
    return Handler


def serve(videos_root: Path, host: str, port: int) -> None:
    if shutil.which("ffprobe") is None:
        raise RuntimeError("ffprobe was not found on PATH")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg was not found on PATH")
    server = ThreadingHTTPServer((host, port), make_handler(videos_root))
    address, actual_port = server.server_address
    print(f"Open http://{address}:{actual_port}", flush=True)
    print(f"Serving videos from {Path(videos_root).resolve()}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Local ego/exo video trim helper")
    parser.add_argument("--videos-root", type=Path, default=DEFAULT_VIDEOS_ROOT)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    serve(args.videos_root, args.host, args.port)


if __name__ == "__main__":
    main()
