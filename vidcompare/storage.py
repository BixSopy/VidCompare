"""Fichiers JSON de `%APPDATA%\\VidCompare`, partagés par la fenêtre et la ligne de commande.

Deux programmes peuvent écrire en même temps : chaque modification relit le fichier sous un verrou,
puis le remplace d'un seul coup. Personne ne voit un fichier à moitié écrit et rien n'est écrasé.
"""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

LOCK_TIMEOUT = 10.0
_local = threading.RLock()          # le verrou de fichier ne protège pas deux fils du même programme


def stamp(path: Path):
    """Change dès que le fichier est remplacé : sert à savoir s'il faut le relire."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size, st.st_ino


def read_json(path: Path, default):
    for attempt in range(5):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except PermissionError:                     # Windows : remplacement en cours ailleurs
            time.sleep(0.02 * (attempt + 1))
        except (OSError, ValueError):
            break
    return default


def write_json(path: Path, data, indent: int | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=indent), encoding="utf-8")
    try:
        for attempt in range(50):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:                 # un lecteur tient encore l'ancien fichier
                time.sleep(0.02)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _lock_byte(handle, lock: bool) -> None:
    handle.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK if lock else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB if lock else fcntl.LOCK_UN)


@contextmanager
def locked(path: Path):
    """Verrou entre programmes, à garder le temps de relire puis réécrire `path`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _local, open(path.with_name(path.name + ".lock"), "a+b") as handle:
        deadline = time.monotonic() + LOCK_TIMEOUT
        while True:
            try:
                _lock_byte(handle, True)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.02)
        try:
            yield
        finally:
            _lock_byte(handle, False)
