"""Preview pictures and lengths of videos, made with ffmpeg if it is installed, and kept."""

from __future__ import annotations

import glob
import hashlib
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from ..core.paths import LOCAL
from .scan import long_path

VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".ts"}
PICTURE = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
SOUND = {".mp3", ".wav", ".flac", ".m4a", ".ogg"}
OPENABLE = VIDEO | PICTURE | SOUND | {".pdf", ".txt"}
SHOTS = (0.12, 0.5, 0.85)  # the three pictures are taken at these places of the video
WINGET = LOCAL + r"\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin"
NO_WINDOW = 0x08000000


def tool(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    hits = sorted(glob.glob(os.path.join(WINGET, f"{name}.exe")))
    return hits[-1] if hits else None


class Previews:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.index = folder / "videos.json"
        self.lock = threading.Lock()
        self.slots = threading.Semaphore(3)
        folder.mkdir(parents=True, exist_ok=True)
        self.failed: set[str] = set()  # only remembered until the next start
        self.known: dict[str, dict] = {}
        if self.index.is_file():
            try:
                self.known = json.loads(self.index.read_text(encoding="utf-8"))
            except ValueError:
                self.known = {}

    @staticmethod
    def key(path: str, size: int, mtime: float) -> str:
        return hashlib.sha256(f"{path.lower()}|{size}|{int(mtime)}".encode()).hexdigest()[:24]

    def seconds(self, key: str) -> float | None:
        return self.known.get(key, {}).get("seconds")

    def picture(self, path: str) -> Path | None:
        """Path of the preview picture, which is made on first use."""
        info = os.stat(long_path(path))
        key = self.key(path, info.st_size, info.st_mtime)
        target = self.folder / f"{key}.jpg"
        if target.is_file():
            return target
        if key in self.failed:
            return None
        with self.slots:
            if not target.is_file():
                self._make(path, key, target)
        return target if target.is_file() else None

    def _make(self, path: str, key: str, target: Path) -> None:
        length = self._probe(path)
        ffmpeg = tool("ffmpeg")
        if not ffmpeg or not length:
            self.failed.add(key)
            return
        self._note(key, {"seconds": length})
        command = [ffmpeg, "-v", "error", "-y"]
        for shot in SHOTS:
            command += ["-ss", f"{length * shot:.2f}", "-an", "-i", path]
        frame = "scale=400:224:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=400:224:-1:-1"
        chain = "".join(f"[{i}:v]trim=end_frame=1,{frame},setsar=1[b{i}];" for i in range(len(SHOTS)))
        joined = "".join(f"[b{i}]" for i in range(len(SHOTS)))
        fresh = target.with_suffix(".new.jpg")
        command += ["-filter_complex", f"{chain}{joined}hstack=inputs={len(SHOTS)}"]
        command += ["-frames:v", "1", "-q:v", "5", str(fresh)]
        self._run(command, 90)
        if fresh.is_file() and fresh.stat().st_size > 0:
            os.replace(fresh, target)
        else:
            self.failed.add(key)

    def _probe(self, path: str) -> float | None:
        ffprobe = tool("ffprobe")
        if not ffprobe:
            return None
        command = [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]
        try:
            return float(self._run(command, 30).strip())
        except ValueError:
            return None

    @staticmethod
    def _run(command: list[str], timeout: int) -> str:
        try:
            done = subprocess.run(command, capture_output=True, timeout=timeout, creationflags=NO_WINDOW, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.decode("utf-8", "replace")

    def _note(self, key: str, facts: dict) -> None:
        with self.lock:
            self.known = {**self.known, key: facts}
            fresh = self.index.with_suffix(".new")
            fresh.write_text(json.dumps(self.known), encoding="utf-8")
            os.replace(fresh, self.index)
