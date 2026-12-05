"""Règle de la gateway : aucun outil ne lit un fichier d'environnement ou de clés.

Elle porte sur le paramètre `file_path` de tout appel, avant l'adaptateur. La liste est une défense
par noms usuels, pas une preuve qu'un fichier autorisé ne contient aucun secret (le masquage de la
sortie reste appliqué).
"""

import fnmatch
from collections.abc import Mapping
from typing import Final
from urllib.parse import unquote

from pydantic import JsonValue

PATH_PARAM: Final = "file_path"
_FORBIDDEN: Final = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    "*.p12",
    "*.pfx",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "*.tfstate",
    "*.tfstate.*",
    "*.tfvars",
    "*.tfvars.json",
    ".envrc",
    "credentials*.json",
    "secrets.yml",
    "secrets.yaml",
    "kubeconfig",
    "*.ppk",
    "*.jks",
    "id_dsa*",
)


def _secret_name(path: str) -> bool:
    parts = [p.strip().lower() for p in path.replace("\\", "/").rstrip("/ \t").split("/")]
    if ".env" in parts[:-1]:  # tout fichier d'un dossier `.env/`
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in _FORBIDDEN)


def reads_secret_file(params: Mapping[str, JsonValue]) -> bool:
    """Le chemin tel quel ET décodé (`%2Eenv`) : le serveur distant peut le décoder."""
    path = params.get(PATH_PARAM)
    return isinstance(path, str) and (_secret_name(path) or _secret_name(unquote(path)))
