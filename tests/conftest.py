"""Les tests ont leur propre dossier de calculs, vide, choisi avant tout import : ils tournent au démarrage du robot, à côté des vrais calculs."""
import os
import shutil
import tempfile

DOSSIER = os.environ["TRADING_CACHE"] = tempfile.mkdtemp(prefix="signaux-tests-")


def pytest_unconfigure():
    shutil.rmtree(DOSSIER, ignore_errors=True)
