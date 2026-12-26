"""Durée empruntée pour un magnet, langue inconnue, fichiers illisibles, écart sur notes arrondies."""
import time

from helpers import audio, make, video
from test_webapp import api  # noqa: F401 - fixture
from vidcompare import webapp
from vidcompare.models import score_gap
from vidcompare.scoring import compare, evaluate
from vidcompare.torrent import TorrentInfo, parse_magnet, torrent_to_media

MAGNET = "magnet:?dn=Film.2024.1080p.WEB-DL.DDP5.1.H.264-GRP&xl=10900000000"


def loaded_file(api, tmp_path, monkeypatch, minutes):  # noqa: F811
    info = make("Film.mkv", [video(), audio("eac3", 6)], size_gb=30, minutes=minutes)
    monkeypatch.setattr(webapp, "load_media", lambda path, ffprobe=None: info)
    api.set_source("A", str(tmp_path / "Film.mkv"))
    api._pool.shutdown(wait=True)


def test_magnet_borrows_the_known_duration(api, tmp_path, monkeypatch):  # noqa: F811
    loaded_file(api, tmp_path, monkeypatch, minutes=155)
    s = api.set_source("B", MAGNET)
    assert "155 min" in s["slots"]["B"]["note"]
    assert any("155 min" in a["text"] for a in s["result"]["alerts"]["B"])
    assert s["result"]["rows"][2]["b"][0].startswith("8,8 Mb/s")        # 12,6 avec les 110 min supposées


def test_season_pack_keeps_the_assumed_duration():
    pack = TorrentInfo("Show.S01.1080p.WEB-DL", [("e1.mkv", 3_000_000_000), ("e2.mkv", 3_000_000_000)])
    assert torrent_to_media(pack, 110, 9300).duration == 6600
    with_sample = TorrentInfo("Film.1080p", [("film.mkv", 8_000_000_000), ("sample.mkv", 50_000_000)])
    assert torrent_to_media(with_sample, 110, 9300).duration == 9300


def test_unknown_language_costs_nothing_unless_audio_is_required():
    info = torrent_to_media(parse_magnet(MAGNET))
    loose = evaluate(info, lang="any")
    assert loose.adjust == 0 and any("Langue inconnue" in w.text for w in loose.warnings)
    assert evaluate(info, lang="audio").adjust == -8
    subs = torrent_to_media(parse_magnet("magnet:?dn=Film.2024.VOSTFR.1080p.WEB-DL-GRP&xl=6000000000"))
    strict = evaluate(subs, lang="audio")                               # sous-titres annoncés : langue connue
    assert strict.adjust == -8 and not any("Langue inconnue" in w.text for w in strict.warnings)


def test_gap_is_computed_on_the_rounded_scores():
    assert score_gap(74.46, 68.149) == 6.4
    ev = evaluate(make("Film.mkv", [video(), audio("eac3", 6)]))
    cmp = compare(ev, ev)
    cmp.total_a, cmp.total_b = 74.46, 68.149
    assert cmp.gap == 6.4


def test_unreadable_files_are_listed(api, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "films"
    folder.mkdir()
    (folder / "casse.mkv").write_bytes(b"x")

    def fail(path, ffprobe=None):
        raise RuntimeError("Invalid data found")
    monkeypatch.setattr(webapp, "load_media", fail)
    api.up_add_folder(str(folder))
    api.up_scan()
    for _ in range(100):
        lib = api.get_state()["library"]
        if not lib["scan"]:
            break
        time.sleep(0.05)
    assert lib["unreadableTotal"] == 1
    assert lib["unreadable"][0]["name"] == "casse.mkv" and lib["unreadable"][0]["error"] == "Invalid data found"
