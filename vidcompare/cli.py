"""Ligne de commande : tout ce que fait la fenêtre, sans fenêtre, avec une sortie JSON.

    python -m vidcompare A.mkv B.torrent            comparaison détaillée (rapport texte, ou --json)
    python -m vidcompare A B C                      classement
    python -m vidcompare noter FILM.mkv             un seul fichier, toutes ses informations
    python -m vidcompare classer DOSSIER            classement de plusieurs fichiers
    python -m vidcompare bibliotheque [DOSSIER...]  pistes d'amélioration et fichiers illisibles
    python -m vidcompare historique [lister | rouvrir ID | supprimer ID | exporter | effacer]
    python -m vidcompare reglages [definir CLE VALEUR | groupe NOM BONUS | dossier CHEMIN]
    python -m vidcompare images A B --sortie DOSSIER
    python -m vidcompare vmaf A B
    python -m vidcompare maj

Un élément est une vidéo, un dossier, un .torrent, un lien magnet ou un rapport MediaInfo (.txt, .nfo).
Ce module s'appuie sur la même classe `Api` que la fenêtre : mêmes réglages, cache et historique.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import __version__, i18n
from .cache import info_to_dict
from .device import PRESETS
from .i18n import t
from .mediainfo import MediaInfoError, parse_mediainfo
from .metrics import fmt
from .report import ranking_rows, text_report
from .scoring import CATEGORY_KEYS, LANG_MODES, LEGACY_LANG_MODES, PROFILES, compare, rank, total_score
from .upgrades import LEVELS, suggestion_rows
from .versions import compare_versions, needs_confirmation
from .webapp import DEVICE_KEYS, MAX_FOLDER_FILES, Api, Store

COMMANDS = ("comparer", "noter", "classer", "bibliotheque", "historique", "reglages", "images", "vmaf", "maj")
REPORT_EXT = {".txt", ".nfo", ".log"}
LEVEL_ALIASES = dict(zip(("meilleur", "bon", "correct"), LEVELS))
YES_NO = {"oui": True, "non": False}


class CliError(Exception):
    def __init__(self, message: str, **details):
        super().__init__(message)
        self.details = details


# --- éléments ----------------------------------------------------------------

def _add(api: Api, element: str, ranked: bool = False):
    """Ajoute un élément à la session ; renvoie son `Item`."""
    if not element.lower().startswith("magnet:"):
        element = os.path.abspath(element)          # l'historique doit pouvoir rouvrir depuis n'importe où
        if Path(element).suffix.lower() in REPORT_EXT:
            try:
                info = parse_mediainfo(Path(element).read_text(encoding="utf-8-sig", errors="replace"))
            except (MediaInfoError, OSError) as exc:
                raise CliError(str(exc), element=element) from exc
            return api._add_report(info, ranked)
    api._toast = None
    item = api._make_item(element, ranked=ranked)
    if item is None:
        raise CliError(api._toast or "unreadable element", element=element)
    return item


def _wait(api: Api) -> None:
    """Attend la fin des analyses lancées en arrière-plan."""
    api._pool.shutdown(wait=True)


def _missing_ffmpeg(api: Api) -> dict:
    return {} if api._ffprobe() else {"ffmpegMissing": True, "install": "winget install Gyan.FFmpeg"}


def _pair(api: Api, a: str, b: str) -> None:
    for tag, element in (("A", a), ("B", b)):
        if os.path.isdir(element):
            raise CliError(t("web.is_folder"), element=element)
        api._slot[tag] = _add(api, element).id
    _wait(api)
    _check(api)


def _check(api: Api) -> None:
    failed = [{"element": i.source, "error": i.error} for i in api._items.values() if i.error]
    if failed:
        raise CliError(failed[0]["error"], failed=failed, **_missing_ffmpeg(api))


# --- mise en forme JSON --------------------------------------------------------

def _detail(api: Api, item, ev, weights: dict) -> dict:
    score = total_score(ev, weights)
    return {
        "name": item.label, "kind": item.kind, "source": item.source,
        "score": None if score is None else round(score, 1), "estimated": ev.info.from_name,
        "resolvedSource": asdict(ev.source),
        "categories": {k: asdict(ev.cats[k]) for k in CATEGORY_KEYS},
        "adjustments": [{"key": k, "label": label, "points": points, "detail": why}
                        for k, label, points, why in ev.adjusts],
        "warnings": [asdict(w) for w in ev.warnings],
        "info": info_to_dict(ev.info),
    }


def _settings_used(api: Api) -> dict:
    return {"profile": api._store.get("profile", "Équilibré"), "weights": api._weights(),
            "device": api._device().to_dict(), "audioPreference": api._lang(),
            "contentLanguage": api._content_lang(), "assumedMinutes": api._runtime()}


def _comparison(api: Api) -> tuple[dict, object]:
    state = api.get_state()                         # compare, et enregistre dans l'historique
    if "error" in state:
        raise CliError(state["error"])
    ia, ib = api._slot["A"], api._slot["B"]
    evals = api._pair_evals(api._evals())
    weights = api._weights()
    result = dict(state["result"])
    result.pop("visual")
    out = {"a": _detail(api, api._items[ia], evals[ia], weights),
           "b": _detail(api, api._items[ib], evals[ib], weights),
           "result": result, "settingsUsed": _settings_used(api)}
    return out, compare(evals[ia], evals[ib], weights)


def _ranking(api: Api, elements: list[str]) -> tuple[dict, list]:
    files = api._expand(elements)
    if not files:
        raise CliError(t("web.no_video"))
    failed = []
    for f in files[:MAX_FOLDER_FILES]:
        try:
            _add(api, f, ranked=True)
        except CliError as exc:
            failed.append({"element": f, "error": str(exc)})
    _wait(api)
    evals = api._evals()
    weights = api._weights()
    ranked = rank([evals[i] for i in evals], weights)
    by_eval = {id(ev): i for i, ev in evals.items()}
    failed += [{"element": i.source, "error": i.error} for i in api._items.values() if i.error]
    out = {"ranking": [{"rank": n, **_detail(api, api._items[by_eval[id(ev)]], ev, weights)}
                       for n, (ev, _) in enumerate(ranked, 1)],
           "unreadable": failed, "capped": len(files) > MAX_FOLDER_FILES,
           "settingsUsed": _settings_used(api), **_missing_ffmpeg(api)}
    return out, ranked


def _ranking_text(ranked) -> str:
    lines = [t("cli.ranking_title"), ""]
    for row in ranking_rows(ranked):
        rank_, name, score, _size, _src, _res, _hdr, _audio, estimated, alerts = row.values()
        est = f" [{t('cli.estimated')}]" if estimated == t("csv.yes") else ""
        alert = f"  ({t('cli.alerts', n=alerts)})" if alerts else ""
        note = "—" if score is None else fmt(score)
        lines.append(f"{rank_:>2}. {note:>5}  {name}{est}{alert}")
    return "\n".join(lines)


def _export(api: Api, path: str, method) -> str:
    """Utilise l'export de la fenêtre, avec le chemin déjà choisi à la place de la boîte de dialogue."""
    api._save_to = os.path.abspath(path)
    state = method()
    if "error" in state:
        raise CliError(state["error"])
    if not os.path.isfile(api._save_to):
        raise CliError(state.get("toast") or "nothing to export")
    return api._save_to


def _write_csv(api: Api, path: str, rows: list[dict]) -> str:
    if not rows:
        raise CliError("nothing to export")
    return _export(api, path, lambda: api._write_csv("export.csv", rows))


# --- commandes ----------------------------------------------------------------

def cmd_comparer(api: Api, args):
    elements = api._expand(args.elements)
    if len(elements) < 2:
        raise CliError(t("cli.need_two"))
    if len(elements) == 2:
        _pair(api, *elements)
        out, cmp = _comparison(api)
        text = text_report(cmp)
    else:
        out, ranked = _ranking(api, elements)
        if out["unreadable"] and not args.json:
            raise CliError(out["unreadable"][0]["error"])
        text = _ranking_text(ranked)
    if args.sortie:
        Path(args.sortie).write_text(text, encoding="utf-8")
        out["reportFile"] = os.path.abspath(args.sortie)
    if args.json:
        return out
    if not args.sortie:
        print(text)
    return None


def cmd_noter(api: Api, args):
    if os.path.isdir(args.element):
        raise CliError(t("web.is_folder"))
    item = _add(api, args.element)
    _wait(api)
    _check(api)
    return {**_detail(api, item, api._evals()[item.id], api._weights()), "settingsUsed": _settings_used(api)}


def cmd_classer(api: Api, args):
    out, ranked = _ranking(api, args.elements)
    if args.csv:
        out["csvFile"] = _write_csv(api, args.csv, ranking_rows(ranked))
    return out


def cmd_bibliotheque(api: Api, args):
    if args.dossiers:                                   # pour cette analyse seulement, rien n'est enregistré
        missing = [d for d in args.dossiers if not os.path.isdir(d)]
        if missing:
            raise CliError("folder not found", folders=missing)
        api._store.overrides["up_folders"] = [os.path.abspath(d) for d in args.dossiers]
    if args.niveau:
        api._store.overrides["up_level"] = LEVEL_ALIASES[args.niveau]
    state = api.up_scan()
    if not state["library"]["folders"]:
        raise CliError(t("web.add_folder_first"))
    while api._scan:
        time.sleep(0.1)
    api._up_limit = dict.fromkeys(api._up_limit, sys.maxsize)
    state = api.get_state()
    lib = state["library"]
    out = {"folders": lib["folders"], "level": lib["level"], "wanted": lib["wanted"], "summary": lib["summary"],
           "films": lib["films"], "series": lib["series"], "unreadable": lib.get("unreadable", []),
           "message": state["toast"], **_missing_ffmpeg(api)}
    if args.csv:
        if not api._up_cache:
            raise CliError(t("web.nothing_to_export"))
        out["csvFile"] = _write_csv(api, args.csv, suggestion_rows(api._up_cache[1], api._up_cache[2]))
    return out


def _hist_id(entry: dict) -> str:
    """Identifiant stable : une paire de fichiers n'apparaît qu'une fois dans l'historique."""
    key = f"{entry['a'].get('source')}\0{entry['b'].get('source')}"
    return hashlib.sha1(key.encode("utf-8", errors="replace")).hexdigest()[:8]


def cmd_historique(api: Api, args):
    history = api._history
    if args.action == "lister":
        return {"history": [{"id": _hist_id(e), **e} for _, e in history.newest_first()]}
    if args.action == "exporter":
        if not args.sortie:
            raise CliError("--sortie is required")
        return {"csvFile": _write_csv(api, args.sortie, history.rows())}
    if args.action == "effacer":
        if not args.confirmer:
            raise CliError("--confirmer is required: this deletes the whole history", entries=len(history.entries))
        removed = len(history.entries)
        api.hist_clear()
        return {"removed": removed}
    index = next((i for i, e in enumerate(history.entries) if _hist_id(e) == args.id), None)
    if index is None:
        raise CliError("unknown history id", id=args.id)
    if args.action == "supprimer":
        entry = history.entries[index]
        api.hist_remove(index)
        return {"removed": {"id": args.id, **entry}}
    state = api.hist_reopen(index)
    if api._slot["A"] is None or api._slot["B"] is None:
        raise CliError(state.get("toast") or "cannot reopen")
    _wait(api)
    _check(api)
    return _comparison(api)[0]


def _settings(api: Api) -> dict:
    state = api.get_state()
    if "error" in state:
        raise CliError(state["error"])
    return {**state["settings"], "theme": state["theme"], "updateCheck": state["updateCheck"],
            "upgradeLevel": api._level(), "folders": state["library"]["folders"],
            "ffprobe": api._ffprobe(), "settingsFile": str(api._store.path), "version": __version__,
            "choices": {"profil": [*PROFILES, "Personnalisé"], "poids": list(CATEGORY_KEYS),
                        "materiel": list(PRESETS), "support": list(DEVICE_KEYS), "resolution-max": ["2160p", "1080p"],
                        "langue-pistes": list(LANG_MODES), "langue-contenu": i18n.CODES,
                        "langue-interface": i18n.CODES, "niveau": list(LEVEL_ALIASES)}}


def _key_value(text: str) -> tuple[str, str]:
    key, sep, value = text.partition("=")
    if not sep:
        raise CliError("expected key=value", value=text)
    return key.strip(), value.strip()


def _integer(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise CliError("expected an integer", value=text) from None


def _one_of(value: str, choices) -> str:
    if value not in choices:
        raise CliError("invalid value", value=value, choices=list(choices))
    return value


def _define(api: Api, key: str, value: str) -> dict:
    if key == "profil":
        return api.set_profile(_one_of(value, [*PROFILES, "Personnalisé"]))
    if key == "poids":
        name, number = _key_value(value)
        return api.set_weight(_one_of(name, CATEGORY_KEYS), _integer(number))
    if key == "materiel":
        return api.set_preset(_one_of(value, PRESETS))
    if key == "support":
        name, answer = _key_value(value)
        return api.set_device(_one_of(name, DEVICE_KEYS), YES_NO[_one_of(answer, YES_NO)])
    if key == "resolution-max":
        return api.set_max_res(_one_of(value, ("2160p", "1080p")))
    if key == "langue-pistes":
        return api.set_lang(_one_of(value, LANG_MODES))
    if key == "langue-contenu":
        return api.set_content_lang(_one_of(value, i18n.CODES))
    if key == "langue-interface":
        return api.set_ui_lang(_one_of(value, i18n.CODES))
    if key == "duree":
        return api.set_runtime(_integer(value))
    if key == "theme":
        return api.set_theme(_one_of(value, ("cinema", "oled")))
    if key == "niveau":
        return api.up_set_level(LEVEL_ALIASES[_one_of(value, LEVEL_ALIASES)])
    if key == "maj-auto":
        return api.set_update_check(YES_NO[_one_of(value, YES_NO)])
    if key == "ffprobe":
        if not os.path.isfile(value):
            raise CliError("file not found", value=value)
        return api.set_ffprobe(os.path.abspath(value))
    raise CliError("unknown setting", value=key)


def cmd_reglages(api: Api, args):
    if args.action == "definir":
        if len(args.args) != 2:
            raise CliError("usage: reglages definir KEY VALUE")
        state = _define(api, *args.args)
    elif args.action == "groupe":
        if args.retirer and len(args.args) == 1:
            state = api.group_remove(args.args[0])
        elif not args.retirer and len(args.args) == 2:
            state = api.group_set(args.args[0], _integer(args.args[1]))
        else:
            raise CliError("usage: reglages groupe NAME BONUS | reglages groupe NAME --retirer")
    elif args.action == "dossier":
        if len(args.args) != 1:
            raise CliError("usage: reglages dossier PATH [--retirer]")
        folder = args.args[0]
        if args.retirer:
            state = api.up_remove_folder(folder if folder in api._store.get("up_folders", [])
                                         else os.path.abspath(folder))
        elif os.path.isdir(folder):
            state = api.up_add_folder(os.path.abspath(folder))
        else:
            raise CliError("folder not found", value=folder)
    else:
        return _settings(api)
    if "error" in state:
        raise CliError(state["error"])
    return _settings(api)


def _visual(api: Api, args):
    _pair(api, args.a, args.b)
    ready = api._visual_ready()
    if not ready:
        raise CliError(t("web.visual_unavailable_short"), **_missing_ffmpeg(api))
    return ready


def cmd_images(api: Api, args):
    a, b, ffmpeg = _visual(api, args)
    target = Path(args.sortie).resolve()
    target.mkdir(parents=True, exist_ok=True)
    frames = []
    try:
        for n, (at, png) in enumerate(api._extract_frames(a, b, ffmpeg), 1):
            out = target / f"comparaison_{n}_{round(at)}s.png"
            shutil.copyfile(png, out)
            frames.append({"seconds": round(at), "file": str(out)})
    except Exception as exc:  # noqa: BLE001 - erreur FFmpeg à montrer telle quelle
        raise CliError(str(exc)) from exc
    return {"left": a.filename, "right": b.filename, "frames": frames,
            "warnings": [asdict(w) for w in compare_versions(a, b)]}


def cmd_vmaf(api: Api, args):
    a, b, _ = _visual(api, args)
    issues = compare_versions(a, b)
    if needs_confirmation(issues) and not args.forcer:
        raise CliError("the two files do not look like the same version; use --forcer to measure anyway",
                       warnings=[asdict(w) for w in issues])
    api.run_vmaf()
    while api._visual["busy"]:
        time.sleep(0.2)
    if api._visual["error"]:
        raise CliError(api._visual["text"])
    return {"vmaf": api._visual["score"], "reference": api._visual["reference"],
            "measured": api._visual["distorted"], "a": a.filename, "b": b.filename,
            "explanation": api._visual["text"], "warnings": [asdict(w) for w in issues]}


def cmd_maj(api: Api, args):
    state = api.check_update()
    return {"current": __version__, "newer": state.get("update"), "message": state.get("toast")}


# --- arguments ------------------------------------------------------------------

def _early_language(args: list[str]) -> str:
    """Langue des textes : --lang s'il est donné, sinon celle des réglages, sinon celle de Windows."""
    for i, a in enumerate(args):
        if a == "--lang" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("--lang="):
            return a.split("=", 1)[1]
    return Store().get("ui_lang") or i18n.detect_system_language()


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    common.add_argument("--lang", choices=i18n.CODES, help=t("cli.lang"))

    # Ces options ne valent que pour cette exécution : les réglages enregistrés ne changent pas.
    scoring = argparse.ArgumentParser(add_help=False)
    scoring.add_argument("--profil", choices=list(PROFILES))
    scoring.add_argument("--poids", help="source=20,audio=30,...")
    scoring.add_argument("--materiel", choices=list(PRESETS))
    scoring.add_argument("--langue", choices=[*LANG_MODES, *LEGACY_LANG_MODES], help=t("cli.audio_pref"))
    scoring.add_argument("--duree", type=int, help=t("cli.runtime"))
    scoring.add_argument("--ffprobe", help=t("cli.ffprobe"))

    ap = argparse.ArgumentParser(prog="vidcompare", description=t("cli.description"))
    sub = ap.add_subparsers(dest="command", required=True)

    def command(name, *parents):
        p = sub.add_parser(name, parents=[common, *parents])
        p.set_defaults(run=globals()[f"cmd_{name}"])
        return p

    p = command("comparer", scoring)
    p.add_argument("elements", nargs="+", help=t("cli.elements"))
    p.add_argument("--sortie", help=t("cli.output"))
    command("noter", scoring).add_argument("element")
    p = command("classer", scoring)
    p.add_argument("elements", nargs="+")
    p.add_argument("--csv")
    p = command("bibliotheque", scoring)
    p.add_argument("dossiers", nargs="*")
    p.add_argument("--niveau", choices=list(LEVEL_ALIASES))
    p.add_argument("--csv")
    p = command("historique", scoring)
    p.add_argument("action", nargs="?", default="lister",
                   choices=("lister", "rouvrir", "supprimer", "exporter", "effacer"))
    p.add_argument("id", nargs="?")
    p.add_argument("--sortie")
    p.add_argument("--confirmer", action="store_true")
    p = command("reglages")
    p.add_argument("action", nargs="?", default="lire", choices=("lire", "definir", "groupe", "dossier"))
    p.add_argument("args", nargs="*")
    p.add_argument("--retirer", action="store_true")
    for name in ("images", "vmaf"):
        p = command(name, scoring)
        p.add_argument("a")
        p.add_argument("b")
        if name == "images":
            p.add_argument("--sortie", required=True)
        else:
            p.add_argument("--forcer", action="store_true")
    command("maj")
    return ap


def _overrides(args) -> dict:
    out: dict = {}
    if args.lang:
        out["ui_lang"] = args.lang
    if getattr(args, "profil", None):
        out.update(profile=args.profil, weights=PROFILES[args.profil])
        if args.profil == "Personnalisé":
            out.pop("weights")
    if getattr(args, "materiel", None):
        out.update(preset=args.materiel, device=PRESETS[args.materiel].to_dict())
    if getattr(args, "langue", None):
        out["lang"] = args.langue
    if getattr(args, "duree", None):
        out["runtime"] = args.duree
    if getattr(args, "ffprobe", None):
        out["ffprobe"] = args.ffprobe
    return out


def _api(args) -> Api:
    api = Api(Store(overrides=_overrides(args)), headless=True)
    if getattr(args, "poids", None):
        weights = dict(api._weights())
        for part in args.poids.split(","):
            key, number = _key_value(part)
            weights[_one_of(key, CATEGORY_KEYS)] = max(0, min(40, _integer(number)))
        api._store.overrides.update(profile="Personnalisé", weights=weights)
    return api


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")     # chinois, arabe... sous Windows
    code = _early_language(argv)
    i18n.set_language(code if code in i18n.CODES else "en")
    if argv and argv[0] not in (*COMMANDS, "-h", "--help"):
        argv.insert(0, "comparer")                  # ancienne forme : vidcompare A B
    args = _parser().parse_args(argv or ["--help"])
    try:
        api = _api(args)
        i18n.set_language(api._ui_lang())
        out = args.run(api, args)
    except (CliError, OSError) as exc:
        if args.json or args.command != "comparer":
            print(json.dumps({"error": str(exc), **getattr(exc, "details", {})}, ensure_ascii=False, indent=1))
        else:
            print(f"{t('web.error_prefix')}{exc}", file=sys.stderr)
        return 2
    if out is not None:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
