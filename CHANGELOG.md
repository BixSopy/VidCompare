# Changelog

## Unreleased
- Claude Code plugin and skill: ask Claude which file is better, without opening the app.
- Command line now covers everything the window does, with JSON output. It uses the saved settings (profile, hardware, languages, runtime), where it used fixed defaults before.
- Comparing a torrent or magnet with a file: its bitrate is estimated from the file's real duration.
- Unknown track language (torrent or magnet name): no penalty in "audio or subtitles" mode, with a warning.
- Library scan: unreadable files are listed.
- Score gap is computed from the rounded scores.
- Settings, history and cache are written safely when two programs run at once.

## 6.1.2
- Visual feedback for every action: spinner on the clicked button, progress bar at the top of the window, and an immediate "looking for videos" banner when scanning or adding large folders (the folder walk no longer freezes the screen).
- App icon.

## 6.1.1
- Installer: no nested winget during a silent install (winget package). Screenshots and project web page. Direct links to views (`#settings`).

## 6.1.0
- Update check: banner when a newer release exists on GitHub. Once a day at launch, or on demand in Settings > Updates. Can be turned off.

## 6.0.0
- Interface, reports, CSV exports and CLI in 10 languages (en, zh, hi, es, ar, fr, bn, pt, ru, id), with a language setting and right-to-left layout for Arabic.
- Preferred track language works for all ten languages.
- Translations are machine-made and need native review.
- Open-source release: MIT license, FFmpeg no longer bundled, installer, CI.

## 5.0.0
- Faster, more reliable frame extraction and VMAF on heavy 4K remuxes; one ffprobe call per file; accessibility and contrast fixes.

## 4.0.0
- Web interface (pywebview), library scan, history, upgrade suggestions, device profiles.
