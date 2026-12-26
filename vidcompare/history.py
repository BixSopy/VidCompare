"""Historique des comparaisons, gardé dans `%APPDATA%\\VidCompare\\historique.json`."""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from . import storage

MAX_ENTRIES = 500


def default_path() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "VidCompare" / "historique.json"


class History:
    def __init__(self, path: Path | None = None):
        self.path = path or default_path()
        self.entries: list[dict] = []
        self._stamp = None
        self.refresh()

    def refresh(self) -> None:
        """Relit le fichier s'il a été modifié par un autre programme."""
        now = storage.stamp(self.path)
        if now != self._stamp:
            self._stamp = now
            self.entries = storage.read_json(self.path, [])

    def _change(self, edit) -> None:
        try:
            with storage.locked(self.path):
                self._stamp = None
                self.refresh()
                edit()
                storage.write_json(self.path, self.entries)
                self._stamp = storage.stamp(self.path)
        except OSError:
            edit()     # l'historique est un confort : une erreur d'écriture ne doit rien bloquer

    def record(self, a: dict, b: dict, winner: str, profile: str, now: datetime | None = None) -> None:
        """Ajoute une comparaison. Si la même paire vient d'être comparée, on met à jour la ligne."""
        entry = {"date": (now or datetime.now()).strftime("%Y-%m-%d %H:%M"),
                 "a": a, "b": b, "winner": winner, "profile": profile}

        def edit():
            same = [i for i, e in enumerate(self.entries)
                    if e["a"].get("source") == a.get("source") and e["b"].get("source") == b.get("source")]
            if same:
                self.entries.pop(same[-1])
            self.entries.append(entry)
            del self.entries[:-MAX_ENTRIES]
        self._change(edit)

    def remove(self, indexes: list[int]) -> None:
        # Les numéros désignent la liste affichée : on retire ces comparaisons-là, où qu'elles soient maintenant.
        doomed = [self.entries[i] for i in set(indexes) if 0 <= i < len(self.entries)]

        def edit():
            self.entries = [e for e in self.entries if e not in doomed]
        self._change(edit)

    def clear(self) -> None:
        def edit():
            self.entries = []
        self._change(edit)

    def newest_first(self) -> list[tuple[int, dict]]:
        return list(reversed(list(enumerate(self.entries))))

    def rows(self) -> list[dict]:
        from .i18n import t
        from .scoring import profile_label
        out = []
        for _, e in self.newest_first():
            out.append({t("csv.date"): e["date"], t("csv.file_a"): e["a"]["name"], t("csv.score_a"): e["a"]["score"],
                        t("csv.file_b"): e["b"]["name"], t("csv.score_b"): e["b"]["score"],
                        t("csv.best"): e["winner"] if e["winner"] in ("A", "B") else t("csv.tie"),
                        t("csv.profile"): profile_label(e.get("profile", ""))})
        return out
