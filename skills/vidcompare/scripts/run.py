"""Lance la ligne de commande de VidCompare depuis le plugin, quel que soit le dossier courant.

N'ouvre jamais de fenêtre : sans argument, affiche l'aide.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
if sys.version_info < (3, 11):
    raise SystemExit('{"error": "Python 3.11 or newer is required"}')

from vidcompare.cli import main  # noqa: E402

raise SystemExit(main())
