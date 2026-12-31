---
name: vidcompare
description: Compare the quality of video files, .torrent files, magnet links or MediaInfo reports and say which one is better, with a score out of 100 and the reasons. Use when the user asks which of two or more files is the best quality ("which one should I keep?", "c'est quoi la meilleure qualité entre ces deux fichiers ?"), asks what a video file contains or how good it is (resolution, HDR, Dolby Vision, Atmos, Remux, fake 4K), wants to rank a folder of movies or episodes, find which ones are worth upgrading, compare frames side by side or measure VMAF, or manage VidCompare's history and settings.
allowed-tools: Bash(python "${CLAUDE_SKILL_DIR}/scripts/run.py" comparer *), Bash(python "${CLAUDE_SKILL_DIR}/scripts/run.py" noter *), Bash(python "${CLAUDE_SKILL_DIR}/scripts/run.py" classer *), PowerShell(python "${CLAUDE_SKILL_DIR}/scripts/run.py" comparer *), PowerShell(python "${CLAUDE_SKILL_DIR}/scripts/run.py" noter *), PowerShell(python "${CLAUDE_SKILL_DIR}/scripts/run.py" classer *)
---

# VidCompare

Everything runs from the command line, inside this session. **Never open the VidCompare window and never
control the mouse, keyboard or screen.** Do not start `VidCompare.exe`, `run_app.py`, `lancer.bat` or
`python -m vidcompare` without arguments: those open the window. Only use the command below.

```bash
python "${CLAUDE_SKILL_DIR}/scripts/run.py" <command> ... --json
```

If `python` is not found, try `py -3`. Quote every path and magnet link. Add `--lang <code>`
(en, zh, hi, es, ar, fr, bn, pt, ru, id) to get the texts in the user's language.

## Commands

| Need | Command |
|---|---|
| Compare two items | `comparer A B --json` |
| Rank three or more, or a folder | `classer FOLDER_OR_FILES... --json` (add `--csv out.csv` to export) |
| Everything about one file | `noter FILE --json` |
| What is worth upgrading, unreadable files | `bibliotheque [FOLDER...] --niveau meilleur\|bon\|correct --json` (`--csv` to export) |
| Text report to a file | `comparer A B --sortie report.txt --json` |
| Side-by-side frames as PNG files | `images A B --sortie DIR --json`, then look at the files and show them |
| VMAF similarity (slow) | `vmaf A B --json` |
| Past comparisons | `historique --json`, `historique rouvrir ID`, `historique exporter --sortie h.csv` |
| Delete history | `historique supprimer ID`, `historique effacer --confirmer` |
| Read settings and allowed values | `reglages --json` |
| Change a setting | `reglages definir KEY VALUE`, `reglages groupe NAME BONUS [--retirer]`, `reglages dossier PATH [--retirer]` |
| Check for a new version (network) | `maj --json` |

An item is a video file, a folder, a `.torrent` file, a `magnet:` link, or a MediaInfo report saved as
`.txt` or `.nfo`. If the user pastes a report in the chat, save it to a temporary `.txt` file first.

Keys for `reglages definir`: `profil`, `poids` (`audio=30`), `materiel`, `support` (`dv=non`),
`resolution-max`, `langue-pistes` (`none`, `any`, `audio`), `langue-contenu`, `langue-interface`,
`duree` (minutes), `theme`, `niveau`, `maj-auto` (`oui`, `non`), `ffprobe`.

## Rules

- Read freely. **Change settings or delete history only when the user asks for it.**
- To try another weighting once, use options, which change nothing saved: `--profil "Home cinéma"`,
  `--poids audio=40,hdr=25`, `--materiel "..."`, `--langue audio`, `--duree 95`.
- Settings, cache and history are those of the desktop app (`%APPDATA%\VidCompare`). Comparisons are
  added to its history.
- VidCompare never searches for or downloads videos. Do not do it on its behalf.

## Reading the result

`result.winner` is `A`, `B` or `égalité` (tie: less than 1 point apart); `result.total` the scores out of 100
and `result.gap` the difference. `result.reasons` gives the main reasons, `result.why` every effect on the
gap, `result.versions` whether the two files look like different cuts. `a` and `b` hold each criterion,
the warnings and the raw media information.

Answer with: the better file, both scores, the two or three reasons that matter, then any `alert` warning.
Do not paste the JSON.

State the limits that apply:

- Scores estimate quality from technical metadata (source, resolution, bitrate, codec, HDR, audio). They
  are not a visual judgment. For a measured comparison of the picture, offer `vmaf` or `images`.
- `estimated: true` means a torrent or magnet: everything is guessed from its name and size, the video was
  not read. Say so. A bitrate computed from an assumed duration may be far off.
- VMAF measures similarity to the file taken as reference, not absolute quality.
- Scores depend on the user's profile and hardware settings (`settingsUsed`): mention it when they explain
  the result.

## When something is missing

`ffmpegMissing: true` or "ffprobe not found": FFmpeg is required to read video files. Offer
`winget install Gyan.FFmpeg`. Python 3.11 or newer is required: offer `winget install Python.Python.3.13`.
**Ask before installing anything.** A new terminal may be needed afterwards. Torrents, magnets and MediaInfo
reports work without FFmpeg.
