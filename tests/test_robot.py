"""Le robot en continu (.github/workflows/signaux-trading.yml) : jamais deux analyses à la fois, sinon chaque ordre sonne deux fois."""
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

TEXTE = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "signaux-trading.yml").read_text(encoding="utf-8")
FAUX_GH = """#!{python}
import json, subprocess, sys
adresse, filtre = sys.argv[2], sys.argv[sys.argv.index("--jq") + 1]
analyses = [dict(id=3, status="completed"), dict(id=2, status="in_progress"), *({autres})]
if "status=" in adresse:                         # la réponse de GitHub le 22/12/2026 à 19 h 10 : l'autre analyse en cours, oubliée
    analyses = [a for a in analyses if a["id"] == 2]
sys.exit(subprocess.run(["jq", "-r", filtre], input=json.dumps(dict(workflow_runs=analyses)), text=True).returncode)
"""


def garde(tmp_path, autres=(), relance=""):
    """Joue l'étape « Une analyse tourne-t-elle déjà ? » telle qu'elle est écrite, avec un faux GitHub. Rend ce qu'elle répond."""
    script = re.search(r"id: garde\n(?: {8}.*\n)*? {8}run: \|\n((?: {10}.*\n)+)", TEXTE).group(1)
    for x, y in {"inputs.relance": relance, "github.repository": "moi/depot", "github.run_id": "2"}.items():
        script = script.replace("${{ " + x + " }}", y)
    assert "${{" not in script
    gh = tmp_path / "gh"
    gh.write_text(FAUX_GH.format(python=sys.executable, autres=list(autres)), encoding="utf-8")
    gh.chmod(0o755)
    sortie = tmp_path / "sortie"
    subprocess.run(["bash", "-e", "-c", textwrap.dedent(script)], check=True, capture_output=True,
                   env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "GITHUB_OUTPUT": str(sortie)})
    return sortie.read_text(encoding="utf-8").strip()


@pytest.mark.skipif(not shutil.which("jq") or not shutil.which("bash"), reason="jq ou bash absent")
def test_le_lancement_de_secours_voit_l_analyse_en_cours(tmp_path):
    """Catch : le 22/12/2026, deux analyses en même temps pendant des heures, parce que GitHub avait oublié la première dans sa liste filtrée."""
    assert garde(tmp_path, [dict(id=1, status="in_progress")]) == "occupe=1"
    (tmp_path / "sortie").unlink()
    assert garde(tmp_path) == "occupe=0"
    (tmp_path / "sortie").unlink()
    assert garde(tmp_path, [dict(id=1, status="in_progress")], relance="true") == "occupe=0"      # la relance attend que celle qui l'a lancée finisse


def test_deux_analyses_ne_tournent_jamais_ensemble():
    """Catch : la vérification se trompe un jour, et la deuxième analyse démarre quand même au lieu d'attendre son tour."""
    taches = re.split(r"^  (\w+):\n", TEXTE.split("\njobs:\n", 1)[1], flags=re.M)[1:]
    continue_ = next(t for n, t in zip(taches[::2], taches[1::2]) if "python -m trading.site" in t)
    avant_etapes = continue_.split("    steps:\n")[0]
    assert re.search(r"^    concurrency:.*\n      group: \S+\n      cancel-in-progress: false\n", avant_etapes, re.M), avant_etapes
    assert "    needs: garde\n" in avant_etapes and "occupe == '0'" in avant_etapes              # le lancement de secours s'arrête avant de faire la queue
