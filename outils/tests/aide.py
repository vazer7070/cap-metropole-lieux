"""Aides communes aux tests : chemin des outils, connexion DuckDB, lieu type, GeoParquet au schéma d’Overture."""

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


def ecrire_places(con, chemin: Path, lignes) -> str:
    """GeoParquet au schéma des lieux Overture ; lignes : (id, lon, lat, nom, catégorie, hiérarchie, confiance, statut,
    [(jeu de données, licence)…]). Retourne le chemin du fichier à lire."""
    con.execute("""CREATE OR REPLACE TEMP TABLE src(id VARCHAR, x DOUBLE, y DOUBLE, nom VARCHAR, cat VARCHAR,
        hier VARCHAR[], conf DOUBLE, statut VARCHAR, sources STRUCT(property VARCHAR, dataset VARCHAR, license VARCHAR)[])""")
    for gid, x, y, nom, cat, hier, conf, statut, sources in lignes:
        con.execute("INSERT INTO src VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [gid, x, y, nom, cat, list(hier), conf, statut,
                     [{"property": "", "dataset": d, "license": l} for d, l in sources]])
    con.execute(f"""COPY (SELECT id, ST_Point(x, y) AS geometry, conf AS confidence,
            {{'primary': nom}} AS names, {{'primary': cat, 'hierarchy': hier}} AS taxonomy,
            hier[1] AS basic_category, statut AS operating_status,
            [{{'freeform': '1 quai du Port', 'locality': 'Marseille', 'postcode': '13002'}}] AS addresses,
            {{'names': {{'primary': NULL::VARCHAR}}}} AS brand, sources,
            {{'xmin': x::FLOAT, 'ymin': y::FLOAT, 'xmax': x::FLOAT, 'ymax': y::FLOAT}} AS bbox
        FROM src) TO '{chemin.as_posix()}' (FORMAT parquet)""")
    return chemin.as_posix()
