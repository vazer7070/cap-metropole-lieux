"""Aides communes aux tests : chemin des outils, connexion DuckDB, lieu type."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import construire  # noqa: E402


def duckdb_spatial():
    """Connexion DuckDB en mémoire avec les extensions de la construction (spatial, httpfs)."""
    return construire.connexion_duckdb(":memory:", threads=2, memoire="1GB")


def lieu(gid="g1", nom="Boulangerie du Port", lat=43.3, lon=5.37, confiance=0.9, sources=("meta",),
         licences=("CDLA-Permissive-2.0",), categorie="bakery", **autres):
    donnees = {
        "gid": gid, "nom": nom, "nom_norm": construire.normaliser_nom(nom), "categorie": categorie,
        "base": None, "lat": lat, "lon": lon, "adresse": None, "commune": None, "cp": None, "marque": None,
        "confiance": confiance, "sources": set(sources), "licences": set(licences),
    }
    donnees.update(autres)
    return donnees
