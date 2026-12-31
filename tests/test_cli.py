"""Ligne de commande : sortie JSON, réglages partagés avec la fenêtre, écritures concurrentes."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import audio, make, video
from test_v2 import REMUX
from test_v3 import REPORT_EN
from vidcompare import cli, groups, webapp
from vidcompare.history import History
from vidcompare.webapp import Store

MAGNET = f"magnet:?dn={REMUX}&xl=55000000000"
OTHER = "magnet:?dn=Film.2024.1080p.WEB-DL.DDP5.1.H.264-GRP&xl=6000000000"


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    groups.reload()

    def call(*argv):
        code = cli.main([*argv, "--json"])
        return code, json.loads(capsys.readouterr().out)
    return call


def settings(tmp_path) -> dict:
    path = tmp_path / "VidCompare" / "reglages.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def test_compare_gives_full_json_and_records_history(run):
    code, out = run(MAGNET, OTHER)
    assert code == 0 and out["result"]["winner"] == "A" and out["result"]["why"]
    assert out["a"]["categories"]["hdr"]["score"] and out["a"]["info"]["from_name"]
    code, listed = run("historique")
    assert len(listed["history"]) == 1
    ident = listed["history"][0]["id"]
    assert run("historique", "rouvrir", ident)[1]["result"]["winner"] == "A"
    assert run("historique", "supprimer", ident)[1]["removed"]["id"] == ident
    assert run("historique")[1]["history"] == []


def test_overrides_for_one_run_are_not_saved(run, tmp_path):
    run("reglages", "definir", "duree", "130")
    code, out = run("comparer", MAGNET, OTHER, "--profil", "Écran SDR", "--poids", "audio=40", "--duree", "90")
    used = out["settingsUsed"]
    assert used["weights"]["audio"] == 40 and used["weights"]["bitrate"] == 28 and used["assumedMinutes"] == 90
    assert settings(tmp_path) == {"runtime": 130}


def test_single_file_report_and_errors(run, tmp_path):
    report = tmp_path / "film.txt"
    report.write_text(REPORT_EN, encoding="utf-8")
    code, out = run("noter", str(report))
    assert code == 0 and out["score"] > 0 and out["info"]["audio"]
    assert run("noter", str(tmp_path / "absent.torrent"))[0] == 2
    assert run("reglages", "definir", "profil", "nimporte")[0] == 2
    assert "--confirmer" in run("historique", "effacer")[1]["error"]


def test_library_lists_unreadable_files_without_saving_the_folder(run, tmp_path, monkeypatch):
    folder = tmp_path / "films"
    folder.mkdir()
    (folder / "Bon.2024.1080p.WEB-DL.mkv").write_bytes(b"x")
    (folder / "casse.mkv").write_bytes(b"x")

    def load(path, ffprobe=None):
        if "casse" in path:
            raise RuntimeError("Invalid data found")
        return make(Path(path).name, [video(1920, 1080, "h264"), audio("aac", 2)])
    monkeypatch.setattr(webapp, "load_media", load)
    csv = tmp_path / "pistes.csv"
    code, out = run("bibliotheque", str(folder), "--csv", str(csv))
    assert code == 0 and out["films"][0]["file"] == "Bon.2024.1080p.WEB-DL.mkv" and out["unreadable"][0]["name"] == "casse.mkv" and csv.exists()
    assert "up_folders" not in settings(tmp_path)


def test_two_programs_do_not_overwrite_each_other(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    window, other = Store(), Store()                    # la fenêtre ouverte, puis la ligne de commande
    other.set("runtime", 130)
    window.set("theme", "oled")
    assert window.get("runtime") == 130 and other.get("theme") == "oled"

    root = Path(__file__).resolve().parent.parent
    code = ("import sys; from vidcompare.history import History\n"
            "for i in range(25):\n"
            "    History().record({'source': f'{sys.argv[1]}{i}', 'name': 'a', 'score': 1},"
            " {'source': 'b', 'name': 'b', 'score': 2}, 'B', 'x')\n")
    procs = [subprocess.Popen([sys.executable, "-c", code, tag], cwd=root) for tag in "xyz"]
    assert [p.wait(timeout=60) for p in procs] == [0, 0, 0]
    assert len(History().entries) == 75


def test_command_line_never_loads_the_window(tmp_path):
    root = Path(__file__).resolve().parent.parent
    code = ("import sys; from vidcompare import cli\n"
            f"cli.main(['comparer', {MAGNET!r}, {OTHER!r}, '--json'])\n"
            "sys.exit('webview' in sys.modules)")
    env = {**os.environ, "APPDATA": str(tmp_path)}
    assert subprocess.run([sys.executable, "-c", code], cwd=root, env=env, capture_output=True, timeout=60).returncode == 0
