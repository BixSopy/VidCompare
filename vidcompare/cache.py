"""Mémoire des analyses : un fichier déjà lu et inchangé n'est pas relu au scan suivant."""
from __future__ import annotations

import os
from dataclasses import asdict
from pathlib import Path

from . import storage
from .models import AudioTrack, MediaInfo


def default_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "VidCompare" / "cache.json"


def _key(path: str) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return f"{path}|{st.st_size}|{st.st_mtime_ns}"


def info_to_dict(info: MediaInfo) -> dict:
    d = asdict(info)
    d.pop("claims", None)
    return d


def info_from_dict(d: dict) -> MediaInfo:
    d = dict(d)
    d["audio"] = [AudioTrack(**t) for t in d.get("audio", [])]
    d.pop("claims", None)
    return MediaInfo(**d)


class Cache:
    def __init__(self, path: Path | None = None):
        self.path = path or default_path()
        self.data: dict[str, dict] = storage.read_json(self.path, {})
        self._new: dict[str, dict] = {}       # analyses pas encore écrites

    def get(self, media_path: str) -> MediaInfo | None:
        k = _key(media_path)
        if k is None or k not in self.data:
            return None
        try:
            return info_from_dict(self.data[k])
        except (TypeError, ValueError):
            return None

    def put(self, media_path: str, info: MediaInfo) -> None:
        k = _key(media_path)
        if k is not None and not info.partial:
            self.data[k] = self._new[k] = info_to_dict(info)

    def save(self) -> None:
        if not self._new:
            return
        try:
            with storage.locked(self.path):
                self.data = {**storage.read_json(self.path, {}), **self._new}
                storage.write_json(self.path, self.data)
            self._new = {}
        except OSError:
            pass   # le cache est un confort : une erreur d'écriture ne doit rien bloquer
