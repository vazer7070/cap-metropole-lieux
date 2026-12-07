#!/usr/bin/env python3
"""Construit les fichiers de lieux par département (format 1) à partir d’Overture Maps.

Étapes :
  a) dernière publication Overture (catalogue STAC) ;
  b) fichiers « place » dont l’emprise touche le périmètre (items STAC) ;
  c) rattachement de chaque lieu à son département par polygone (contours officiels IGN) ;
  d) filtres, normalisation et fusion des doublons ;
  e) un fichier SQLite par département, compressé (gzip), SHA-256 et manifest.json.

Le journal ne contient que des comptes, des durées et des tailles : aucun nom de lieu, aucune position.
Voir README.md (format 1, méthode, seuils) et DONNEES-LICENCES.md.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
import logging
import math
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

FORMAT = 1
USER_AGENT = "CapMetropole-tools/1.0"
DUCKDB_VERSION = "2.0.1"

STAC_CATALOGUE = "https://stac.overturemaps.org/catalog.json"
STAC_RACINE = "https://stac.overturemaps.org"
WFS_IGN = "https://data.geopf.fr/wfs/ows"
COUCHE_IGN = "ADMINEXPRESS-COG.LATEST:departement"
PAUSE_IGN_S = 1.2
CONTOURS_PAR_REQUETE = 10

# Départements que l’application connaît (res/raw/registry.json de l’application, 101 codes INSEE).
DEPARTEMENTS = tuple(
    [f"{n:02d}" for n in range(1, 20)]
    + ["2A", "2B"]
    + [f"{n:02d}" for n in range(21, 96)]
    + ["971", "972", "973", "974", "976"]
)

# Seuil mesuré (README, « Confiance minimale ») : sous 0,40, 6 à 9 % des lieux seulement sont confirmés par OSM.
SEUIL_CONFIANCE = 0.40
STATUTS_FERMES = ("permanently_closed", "temporarily_closed")
SOURCE_SEULE_EXCLUE = "BrightQuery"
# Entrée ajoutée par Overture lui-même (calcul de la confiance) : ce n’est pas une source de lieux.
SOURCES_TECHNIQUES = ("Overture",)
# Liste blanche des licences (identifiants SPDX de sources[].license). Un lieu dont une source, entrée technique
# comprise, porte une autre licence (ou aucune) est écarté et compté (motif licence_non_permise). La même liste est
# vérifiée par l’application (PlacesPack) : la tenir identique aux deux endroits. Textes joints : dossier licences/.
LICENCES_PERMISES = ("CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0")

# Catégories exclues : nœuds de taxonomy.hierarchy (tout le sous-arbre est exclu), sauf CATEGORIES_GARDEES.
# Règle : on écarte ce qui n’accueille pas de public sur place (service chez le client ou en ligne, entreprise
# sans accueil, organisation sans lieu, logement d’un particulier). Liste commentée dans README.md.
CATEGORIES_EXCLUES = (
    # services rendus chez le client (artisans, ménage, jardin…) : siège souvent au domicile d’une personne
    "home_service",
    "building_or_construction_service",
    # entreprises sans accueil du public
    "b2b_service",
    "corporate_or_business_office",
    "industrial_facility_or_service",
    "environmental_or_ecological_service",
    "software_development",
    "computer_hardware_company",
    "machine_shop",
    "elevator_service",
    "commercial_refrigeration",
    "janitorial_service",
    "cleaning_service",
    "advertising_agency",
    "marketing_agency",
    "internet_marketing_service",
    "social_media_agency",
    "public_relations",
    "writing_service",
    "business_consulting",
    "broadcasting_media_production",
    "media_news_company",
    "media_agency",
    "publisher",
    "print_media",
    "music_production",
    "record_label",
    "movie_television_studio",
    "theatrical_production",
    "radio_station",
    "media_service",
    # services à domicile, en ligne ou itinérants, souvent au nom d’une personne
    "design_service",
    "event_or_party_service",
    "event_photography_service",
    "spiritual_advising",
    "life_coach",
    "fitness_trainer",
    "dog_trainer",
    "nanny_service",
    "personal_assistant",
    "house_sitting",
    "food_delivery_service",
    "taxi_or_ride_share_service",
    # organisations sans lieu à visiter
    "sport_league",
    "sport_team",
    "political_organization",
    "political_party_office",
    # logements de particuliers
    "private_lodging",
)
CATEGORIES_GARDEES = (
    # boutiques sous home_service : on peut s’y rendre
    "sewing_and_alterations",
    "tailor",
    "key_and_locksmith",
    "recycling_center",
)

DISTANCE_FUSION_M = 30.0
DISTANCE_COTE_M = 1000.0
PAS_GRILLE_DEG = 0.1
MARGE_COTE_DEG = 0.015

# {lecture_ign} : date (UTC) de lecture des contours IGN. La couche lue est la plus récente du service
# (ADMINEXPRESS-COG.LATEST) ; son édition n’est pas lue, seule la date de lecture est connue.
ATTRIBUTION = (
    "Lieux : Overture Maps Foundation (overturemaps.org), publication {publication} ; "
    "sources et licences par lieu (colonnes sources et licences) : CDLA-Permissive-2.0, Apache-2.0 "
    "(Foursquare : Copyright 2024 Foursquare Labs, Inc., données transformées au schéma Overture) ou CC0-1.0. "
    "Découpage par département : IGN, ADMIN EXPRESS COG (contours lus le {lecture_ign}), Licence Ouverte 2.0."
)

COLONNES_LIEU = (
    ("id", "INTEGER PRIMARY KEY"),
    ("nom", "TEXT NOT NULL"),
    ("nom_norm", "TEXT NOT NULL"),
    ("categorie", "TEXT NOT NULL"),
    ("base", "TEXT"),
    ("lat", "REAL NOT NULL"),
    ("lon", "REAL NOT NULL"),
    ("adresse", "TEXT"),
    ("commune", "TEXT"),
    ("cp", "TEXT"),
    ("marque", "TEXT"),
    ("confiance", "REAL"),
    ("sources", "TEXT"),
    ("licences", "TEXT"),
)
INDEX_LIEU = (
    ("idx_lieu_lat", "lat"),
    ("idx_lieu_categorie_lat", "categorie, lat"),
    ("idx_lieu_nom_norm", "nom_norm"),
)
CLES_META = ("format", "overture", "departement", "genere", "attribution")

MOTIFS = ("ferme", "sans_source", "brightquery_seul", "sans_nom", "sans_categorie", "categorie_exclue",
          "licence_non_permise", "confiance")

journal = logging.getLogger("lieux")
_octets_http = {"stac": 0, "ign": 0}


# --------------------------------------------------------------------------------------------------
# Normalisation
# --------------------------------------------------------------------------------------------------

_LIGATURES = str.maketrans({"œ": "oe", "Œ": "OE", "æ": "ae", "Æ": "AE", "ß": "ss", "ẞ": "SS"})


def normaliser_nom(texte: str | None) -> str:
    """nom_norm du format 1 : minuscules, sans accents, ponctuation remplacée par une espace, espaces simples.

    Définition exacte (à reproduire dans l’application pour le texte cherché) :
    1. œ→oe, æ→ae, ß→ss ; 2. décomposition Unicode NFD et retrait des marques (catégories Mn, Mc, Me) ;
    3. minuscules ; 4. tout point de code qui n’est ni une lettre (L*) ni un chiffre décimal (Nd) devient une espace ;
    5. espaces multiples réduites à une seule, sans espace au début ni à la fin.
    """
    if not texte:
        return ""
    texte = unicodedata.normalize("NFD", texte.translate(_LIGATURES))
    texte = "".join(c for c in texte if unicodedata.category(c) not in ("Mn", "Mc", "Me")).lower()
    texte = "".join(c if (unicodedata.category(c)[0] == "L" or unicodedata.category(c) == "Nd") else " " for c in texte)
    return " ".join(texte.split())


def nettoyer_texte(texte: str | None) -> str | None:
    """Espaces de début et de fin retirées, blancs internes réduits à une espace ; None si vide."""
    if texte is None:
        return None
    propre = " ".join("".join(" " if unicodedata.category(c)[0] in ("C", "Z") else c for c in texte).split())
    return propre or None


def departement_du_cp(cp: str | None) -> str | None:
    """Département d’un code postal français (5 chiffres) : 971 à 976, 2A/2B pour 20xxx, sinon les 2 premiers chiffres."""
    if not cp or not re.fullmatch(r"[0-9]{5}", cp):
        return None
    if cp.startswith("97"):
        return cp[:3]
    if cp.startswith("20"):
        return "2A" if cp[2] <= "1" else "2B"
    return cp[:2]


def nettoyer_cp(cp: str | None, departement: str | None = None) -> str | None:
    """Code postal à 5 chiffres. Un code à 4 chiffres (zéro initial perdu) est complété s’il tombe dans le département."""
    cp = nettoyer_texte(cp)
    if cp is None:
        return None
    if re.fullmatch(r"[0-9]{5}", cp):
        return cp
    if re.fullmatch(r"[0-9]{4}", cp):
        complete = "0" + cp
        if departement is None or departement_du_cp(complete) == departement:
            return complete
    return None


def liste_unique(valeurs) -> str | None:
    """Valeurs uniques triées, séparées par une virgule ; None si aucune."""
    propres = sorted({v.strip() for v in valeurs if v and v.strip()})
    return ",".join(propres) or None


# --------------------------------------------------------------------------------------------------
# Filtres (expression SQL unique, testée dans tests/test_filtres.py)
# --------------------------------------------------------------------------------------------------

def _liste_sql(valeurs) -> str:
    return "[" + ", ".join("'" + v.replace("'", "''") + "'" for v in valeurs) + "]"


def sql_motif(seuil: float = SEUIL_CONFIANCE) -> str:
    """Expression SQL (DuckDB) du motif d’exclusion, NULL si le lieu est gardé.

    Colonnes attendues : statut, ds (liste des jeux de données des sources), nom, categorie, hier (taxonomy.hierarchy),
    lic (licences des sources, dans l’ordre de ds), confiance. L’ordre des cas fixe le motif compté quand plusieurs
    s’appliquent.
    """
    techniques = _liste_sql(SOURCES_TECHNIQUES)
    techniques_bq = _liste_sql(SOURCES_TECHNIQUES + (SOURCE_SEULE_EXCLUE,))
    permises = _liste_sql(LICENCES_PERMISES)
    return f"""CASE
        WHEN statut IN ({", ".join("'" + s + "'" for s in STATUTS_FERMES)}) THEN 'ferme'
        WHEN len(list_filter(coalesce(ds, []), lambda d: d IS NOT NULL AND NOT list_contains({techniques}, d))) = 0
            THEN 'sans_source'
        WHEN len(list_filter(coalesce(ds, []), lambda d: d IS NOT NULL AND NOT list_contains({techniques_bq}, d))) = 0
            THEN 'brightquery_seul'
        WHEN nom IS NULL OR trim(nom) = '' THEN 'sans_nom'
        WHEN categorie IS NULL OR trim(categorie) = '' THEN 'sans_categorie'
        WHEN list_has_any(list_append(coalesce(hier, []), categorie), {_liste_sql(CATEGORIES_EXCLUES)})
             AND NOT list_has_any(list_append(coalesce(hier, []), categorie), {_liste_sql(CATEGORIES_GARDEES)})
            THEN 'categorie_exclue'
        WHEN len(list_filter(coalesce(lic, []), lambda l: l IS NULL OR NOT list_contains({permises}, l))) > 0
            THEN 'licence_non_permise'
        WHEN confiance IS NULL OR confiance < {float(seuil)!r} THEN 'confiance'
        ELSE NULL END"""


def sql_cp_departement(colonne: str) -> str:
    """Même règle que departement_du_cp(nettoyer_cp(cp)) sans contrôle du département, en SQL."""
    cp = f"(CASE WHEN regexp_full_match(trim({colonne}), '[0-9]{{5}}') THEN trim({colonne}) " \
         f"WHEN regexp_full_match(trim({colonne}), '[0-9]{{4}}') THEN '0' || trim({colonne}) END)"
    return f"""(CASE WHEN {cp} IS NULL THEN NULL
        WHEN starts_with({cp}, '97') THEN substr({cp}, 1, 3)
        WHEN starts_with({cp}, '20') THEN (CASE WHEN substr({cp}, 3, 1) <= '1' THEN '2A' ELSE '2B' END)
        ELSE substr({cp}, 1, 2) END)"""


# --------------------------------------------------------------------------------------------------
# Réseau (bibliothèque standard)
# --------------------------------------------------------------------------------------------------

def lire_url(url: str, compteur: str = "stac", essais: int = 2, delai: float = 5.0) -> bytes:
    requete = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for essai in range(essais):
        try:
            with urllib.request.urlopen(requete, timeout=180) as reponse:
                corps = reponse.read()
                _octets_http[compteur] = _octets_http.get(compteur, 0) + len(corps)
                return corps
        except urllib.error.HTTPError as erreur:
            if erreur.code in (429, 502, 503, 504) and essai + 1 < essais:
                time.sleep(delai)
                continue
            raise
        except urllib.error.URLError:
            if essai + 1 < essais:
                time.sleep(delai)
                continue
            raise
    raise RuntimeError("inaccessible : " + url)


def lire_json(url: str, compteur: str = "stac") -> dict:
    return json.loads(lire_url(url, compteur))


def derniere_publication(catalogue: dict) -> str:
    """Publication la plus récente du catalogue STAC d’Overture (champ « latest », sinon lien enfant marqué)."""
    candidat = catalogue.get("latest")
    if not candidat:
        for lien in catalogue.get("links", []):
            if lien.get("rel") == "child" and lien.get("latest"):
                candidat = lien["href"].rstrip("/").split("/")[-2]
    if not candidat or not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d+", candidat):
        raise ValueError("publication Overture introuvable dans le catalogue STAC")
    return candidat


def items_stac(publication: str, theme: str, type_: str) -> list[dict]:
    """Fichiers GeoParquet d’une collection STAC : [{"bbox": [xmin, ymin, xmax, ymax], "url": https…}]."""
    collection = lire_json(f"{STAC_RACINE}/{publication}/{theme}/{type_}/collection.json")
    liens = [lien["href"] for lien in collection.get("links", []) if lien.get("rel") == "item"]
    base = f"{STAC_RACINE}/{publication}/{theme}/{type_}/"
    liens = [lien if lien.startswith("http") else urllib.parse.urljoin(base, lien) for lien in liens]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        items = list(pool.map(lire_json, liens))
    resultat = []
    for item in items:
        aws = item.get("assets", {}).get("aws", {})
        url = aws.get("href") or ""
        if url.startswith("s3://"):
            # Lecture en HTTPS : même objet, sans identifiants.
            seau, _, cle = url[5:].partition("/")
            url = f"https://{seau}.s3.us-west-2.amazonaws.com/{cle}"
        if url and item.get("bbox"):
            resultat.append({"bbox": [float(v) for v in item["bbox"][:4]], "url": url})
    if not resultat:
        raise RuntimeError(f"aucun fichier STAC pour {theme}/{type_}")
    return resultat


def intersecte(a, b) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def fichiers_touchant(items: list[dict], emprise) -> list[str]:
    return sorted(item["url"] for item in items if intersecte(item["bbox"], emprise))


def grouper_emprises(emprises: dict[str, list[float]], marge: float = 0.5) -> list[list[float]]:
    """Regroupe les emprises voisines (à moins de « marge » degrés) : une lecture Overture par groupe."""
    groupes = [list(b) for b in emprises.values()]
    change = True
    while change:
        change = False
        for i in range(len(groupes)):
            for j in range(i + 1, len(groupes)):
                a, b = groupes[i], groupes[j]
                if intersecte([a[0] - marge, a[1] - marge, a[2] + marge, a[3] + marge], b):
                    groupes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del groupes[j]
                    change = True
                    break
            if change:
                break
    return sorted(groupes)


def emprise_geojson(geometrie: dict) -> list[float]:
    xs, ys = [], []

    def parcourir(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for sous in c:
                parcourir(sous)

    parcourir(geometrie["coordinates"])
    return [min(xs), min(ys), max(xs), max(ys)]


def telecharger_contours(codes: list[str], dossier: Path) -> dict[str, Path]:
    """Contours officiels des départements (IGN, ADMIN EXPRESS COG, WFS de la Géoplateforme), en GeoJSON WGS 84."""
    dossier.mkdir(parents=True, exist_ok=True)
    chemins: dict[str, Path] = {}
    for debut in range(0, len(codes), CONTOURS_PAR_REQUETE):
        lot = codes[debut:debut + CONTOURS_PAR_REQUETE]
        if debut:
            time.sleep(PAUSE_IGN_S)
        parametres = {
            "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": COUCHE_IGN,
            "OUTPUTFORMAT": "application/json", "SRSNAME": "EPSG:4326",
            "PROPERTYNAME": "code_insee,nom_officiel,geometrie",
            "CQL_FILTER": "code_insee IN (" + ",".join("'" + c + "'" for c in lot) + ")",
        }
        donnees = json.loads(lire_url(WFS_IGN + "?" + urllib.parse.urlencode(parametres), "ign", essais=3, delai=10))
        for entite in donnees.get("features", []):
            code = entite["properties"]["code_insee"]
            chemin = dossier / f"{code}.geojson"
            chemin.write_text(json.dumps(entite["geometry"]), encoding="utf-8")
            chemins[code] = chemin
    manquants = sorted(set(codes) - set(chemins))
    if manquants:
        raise RuntimeError("contours IGN manquants : " + ",".join(manquants))
    return chemins


def filtre_emprise_ign(emprise) -> str:
    """Filtre CQL des départements dont le contour touche l’emprise (lon/lat, CRS:84)."""
    x0, y0, x1, y1 = (float(v) for v in emprise)
    return f"BBOX(geometrie,{x0!r},{y0!r},{x1!r},{y1!r},'CRS:84')"


def codes_voisins(groupes: list[list[float]], connus: set[str]) -> list[str]:
    """Départements du périmètre, hors « connus », dont le contour touche une emprise de lecture.

    Sert aux constructions partielles (--departements) : ces voisins sont chargés pour le rattachement mais pas
    écrits, si bien qu’un lieu situé chez un voisin lui revient, comme dans la construction complète.
    """
    trouves: set[str] = set()
    for numero, groupe in enumerate(groupes):
        if numero:
            time.sleep(PAUSE_IGN_S)
        parametres = {
            "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": COUCHE_IGN,
            "OUTPUTFORMAT": "application/json", "PROPERTYNAME": "code_insee", "CQL_FILTER": filtre_emprise_ign(groupe),
        }
        donnees = json.loads(lire_url(WFS_IGN + "?" + urllib.parse.urlencode(parametres), "ign", essais=3, delai=10))
        trouves.update(entite["properties"]["code_insee"] for entite in donnees.get("features", []))
    return sorted((trouves & set(DEPARTEMENTS)) - connus, key=cle_departement)


# --------------------------------------------------------------------------------------------------
# DuckDB : lecture, rattachement
# --------------------------------------------------------------------------------------------------

def connexion_duckdb(chemin: Path | str = ":memory:", threads: int = 4, memoire: str = "4GB", tmp: Path | None = None):
    import duckdb

    if duckdb.__version__ != DUCKDB_VERSION:
        raise RuntimeError(f"DuckDB {DUCKDB_VERSION} attendu (épinglé), {duckdb.__version__} trouvé")
    con = duckdb.connect(str(chemin))
    for extension in ("spatial", "httpfs"):
        con.execute(f"INSTALL {extension}")
        con.execute(f"LOAD {extension}")
    con.execute("SET geometry_always_xy = true")
    con.execute(f"SET threads = {int(threads)}")
    con.execute(f"SET memory_limit = '{memoire}'")
    con.execute("SET preserve_insertion_order = false")
    if tmp is not None:
        tmp.mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    return con


def charger_departements(con, contours: dict[str, str]) -> None:
    """contours : code → GeoJSON (texte). Crée dep(code, geom, xmin, ymin, xmax, ymax)."""
    con.execute("CREATE OR REPLACE TEMP TABLE dep_brut(code VARCHAR, geom GEOMETRY)")
    for code, texte in sorted(contours.items()):
        con.execute("INSERT INTO dep_brut SELECT ?, ST_MakeValid(ST_GeomFromGeoJSON(?))", [code, texte])
    con.execute("""CREATE OR REPLACE TABLE dep AS SELECT code, geom, ST_XMin(geom) xmin, ST_YMin(geom) ymin,
        ST_XMax(geom) xmax, ST_YMax(geom) ymax FROM dep_brut""")
    con.execute("DROP TABLE dep_brut")


def decouper_departements(con, pas: float = PAS_GRILLE_DEG) -> int:
    """Découpe chaque contour sur une grille régulière : de petits morceaux rendent le test point-polygone rapide."""
    con.execute(f"""CREATE OR REPLACE TABLE piece AS
        WITH cellule AS (
            SELECT code, geom, ST_MakeEnvelope(x * {pas}, y * {pas}, (x + 1) * {pas}, (y + 1) * {pas}) boite
            FROM dep,
                 range(CAST(floor(xmin / {pas}) AS BIGINT), CAST(floor(xmax / {pas}) AS BIGINT) + 1) rx(x),
                 range(CAST(floor(ymin / {pas}) AS BIGINT), CAST(floor(ymax / {pas}) AS BIGINT) + 1) ry(y)
        ), morceau AS (
            SELECT code, ST_Intersection(geom, boite) geom FROM cellule WHERE ST_Intersects(geom, boite)
        )
        SELECT code, geom, ST_XMin(geom) xmin, ST_YMin(geom) ymin, ST_XMax(geom) xmax, ST_YMax(geom) ymax
        FROM morceau WHERE NOT ST_IsEmpty(geom)""")
    return con.execute("SELECT count(*) FROM piece").fetchall()[0][0]


def rattacher(con, table: str = "lieu", distance_cote_m: float = DISTANCE_COTE_M, marge: float = MARGE_COTE_DEG) -> None:
    """Crée rattache(gid, code, mode).

    1. polygone : le point est dans (ou sur le bord de) un contour ; sur une limite commune, le plus petit code gagne ;
    2. côte : sinon, pour un lieu gardé, le département le plus proche à moins de distance_cote_m, à condition que le
       code postal du lieu désigne ce même département (lieux sur un quai, une plage, un ponton, en mer près du bord).
    """
    con.execute(f"""CREATE OR REPLACE TABLE rattache AS
        SELECT l.gid, min(p.code) AS code, 'polygone' AS mode
        FROM {table} l JOIN piece p ON ST_Intersects(p.geom, ST_Point(l.lon, l.lat))
        GROUP BY l.gid""")
    con.execute(f"""INSERT INTO rattache
        WITH candidat AS (
            SELECT l.gid, p.code, ST_Distance_Sphere(ST_ClosestPoint(p.geom, ST_Point(l.lon, l.lat)), ST_Point(l.lon, l.lat)) d
            FROM {table} l
            JOIN piece p ON l.lon BETWEEN p.xmin - {marge} AND p.xmax + {marge}
                        AND l.lat BETWEEN p.ymin - {marge} AND p.ymax + {marge}
            WHERE l.motif IS NULL
              AND NOT EXISTS (SELECT 1 FROM rattache r WHERE r.gid = l.gid)
              AND {sql_cp_departement('l.cp')} = p.code
        )
        SELECT gid, arg_min(code, d), 'cote' FROM candidat WHERE d <= {float(distance_cote_m)!r} GROUP BY gid""")


def sql_lecture_places(fichiers: list[str], emprise, seuil: float) -> str:
    xmin, ymin, xmax, ymax = (float(v) for v in emprise)
    liste = "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in fichiers) + "]"
    garde = "motif IS NULL"
    # Les licences d’un lieu écarté pour licence_non_permise restent lues : le bilan nomme les licences hors liste.
    return f"""
        SELECT gid, lon, lat, motif,
               CASE WHEN {garde} THEN nom END nom, CASE WHEN {garde} THEN categorie END categorie,
               CASE WHEN {garde} THEN base END base, CASE WHEN {garde} THEN confiance END confiance,
               CASE WHEN {garde} THEN adresse END adresse, CASE WHEN {garde} THEN commune END commune,
               CASE WHEN {garde} THEN cp END cp, CASE WHEN {garde} THEN marque END marque,
               CASE WHEN {garde} THEN ds END ds,
               CASE WHEN {garde} OR motif = 'licence_non_permise' THEN lic END lic
        FROM (
            SELECT *, {sql_motif(seuil)} AS motif FROM (
                SELECT id AS gid, ST_X(geometry) AS lon, ST_Y(geometry) AS lat,
                       names."primary" AS nom, taxonomy."primary" AS categorie, taxonomy.hierarchy AS hier,
                       basic_category AS base, confidence AS confiance, operating_status AS statut,
                       addresses[1].freeform AS adresse, addresses[1].locality AS commune, addresses[1].postcode AS cp,
                       brand.names."primary" AS marque,
                       list_transform(sources, lambda s: s.dataset) AS ds,
                       list_transform(sources, lambda s: s.license) AS lic
                FROM read_parquet({liste})
                WHERE bbox.xmin BETWEEN {xmin} AND {xmax} AND bbox.ymin BETWEEN {ymin} AND {ymax}
            )
        )"""


def compter_motifs(con, codes) -> dict[str, dict]:
    """Rapport de construction, par département de « codes » : lieux gardés (« garde ») et écartés par motif.

    Lit les tables lieu (gid, motif) et rattache (gid, code). Chaque motif de MOTIFS est présent, à 0 s’il ne
    s’applique à aucun lieu : un motif nouveau ou rare reste visible dans le bilan.
    """
    stats: dict[str, dict] = {code: {"garde": 0, **{motif: 0 for motif in MOTIFS}} for code in codes}
    comptes = con.execute("""SELECT r.code, coalesce(l.motif, 'garde'), count(*) FROM lieu l JOIN rattache r USING (gid)
        GROUP BY ALL""").fetchall()
    for code, motif, nombre in comptes:
        if code in stats:
            stats[code][motif] = nombre
    return stats


def totaux_motifs(stats: dict[str, dict]) -> dict[str, int]:
    """Lieux écartés par motif, tous départements de « stats » réunis (ordre de MOTIFS)."""
    return {motif: sum(compte.get(motif, 0) for compte in stats.values()) for motif in MOTIFS}


def licences_hors_liste(con, codes) -> dict[str, int]:
    """Licences hors liste blanche des lieux écartés pour ce motif et rattachés à « codes » : licence → lieux.

    Une source sans licence est comptée sous « (aucune) ». Un lieu à deux licences hors liste compte pour chacune.
    """
    lignes = con.execute(f"""SELECT licence, count(DISTINCT gid) FROM (
            SELECT l.gid, unnest(l.lic) AS licence FROM lieu l JOIN rattache r USING (gid)
            WHERE l.motif = 'licence_non_permise' AND list_contains(?, r.code))
        WHERE licence IS NULL OR NOT list_contains({_liste_sql(LICENCES_PERMISES)}, licence)
        GROUP BY ALL""", [list(codes)]).fetchall()
    return dict(sorted(("(aucune)" if licence is None else licence, nombre) for licence, nombre in lignes))


def octets_lus_duckdb(con) -> int:
    """Octets reçus par DuckDB (réponses GET), d’après son journal HTTP ; -1 si indisponible."""
    try:
        lignes = con.execute("SELECT message FROM duckdb_logs WHERE type = 'HTTP'").fetchall()
    except Exception:  # journal absent
        return -1
    total = 0
    for (message,) in lignes:
        if "'type': GET" in message:
            m = re.search(r"'response':.*?Content-Length=(\d+)", message)
            if m:
                total += int(m.group(1))
    return total


# --------------------------------------------------------------------------------------------------
# Fusion des doublons internes
# --------------------------------------------------------------------------------------------------

def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6371008.8 * math.hypot(x, y)


CHAMPS_COMPLETES = ("base", "adresse", "commune", "cp", "marque")


def fusionner(lieux: list[dict], distance_max: float = DISTANCE_FUSION_M) -> tuple[list[dict], int]:
    """Fusionne les lieux de même nom_norm à moins de distance_max mètres.

    Dans chaque nom, les lieux sont pris par confiance décroissante (puis plus complets, puis gid) ; un lieu à moins
    de distance_max d’un lieu déjà gardé s’y fond : sources et licences réunies, champs vides complétés, la confiance
    gardée est la plus haute. Pas d’enchaînement : la distance se mesure au lieu gardé. Retourne (lieux, fusions).
    """
    par_nom: dict[str, list[dict]] = {}
    for lieu in lieux:
        par_nom.setdefault(lieu["nom_norm"], []).append(lieu)
    garde: list[dict] = []
    fusions = 0
    pas_lat = 0.0005
    for groupe in par_nom.values():
        if len(groupe) == 1:
            garde.append(groupe[0])
            continue
        groupe.sort(key=lambda l: (-(l["confiance"] or 0.0), -sum(l[c] is not None for c in CHAMPS_COMPLETES), l["gid"]))
        grille: dict[tuple[int, int], list[dict]] = {}
        for lieu in groupe:
            pas_lon = pas_lat / max(0.2, math.cos(math.radians(lieu["lat"])))
            ci, cj = math.floor(lieu["lat"] / pas_lat), math.floor(lieu["lon"] / pas_lon)
            cible = None
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    for autre in grille.get((ci + di, cj + dj), ()):
                        if distance_m(lieu["lat"], lieu["lon"], autre["lat"], autre["lon"]) <= distance_max:
                            cible = autre
                            break
                    if cible:
                        break
                if cible:
                    break
            if cible is None:
                grille.setdefault((ci, cj), []).append(lieu)
                garde.append(lieu)
                continue
            fusions += 1
            cible["sources"] = cible["sources"] | lieu["sources"]
            cible["licences"] = cible["licences"] | lieu["licences"]
            for champ in CHAMPS_COMPLETES:
                if cible[champ] is None and lieu[champ] is not None:
                    cible[champ] = lieu[champ]
            if (lieu["confiance"] or 0.0) > (cible["confiance"] or 0.0):
                cible["confiance"] = lieu["confiance"]
    return garde, fusions


def preparer_lieu(ligne: tuple, departement: str) -> dict | None:
    """Ligne DuckDB → lieu normalisé ; None si le nom normalisé est vide."""
    gid, lon, lat, nom, categorie, base, confiance, adresse, commune, cp, marque, ds, lic = ligne
    nom = nettoyer_texte(nom)
    nom_norm = normaliser_nom(nom)
    if not nom or not nom_norm:
        return None
    paires = [(d, l) for d, l in zip(ds or [], lic or []) if d and d not in SOURCES_TECHNIQUES]
    return {
        "gid": gid,
        "nom": nom,
        "nom_norm": nom_norm,
        "categorie": categorie.strip(),
        "base": nettoyer_texte(base),
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "adresse": nettoyer_texte(adresse),
        "commune": nettoyer_texte(commune),
        "cp": nettoyer_cp(cp, departement),
        "marque": nettoyer_texte(marque),
        "confiance": None if confiance is None else round(float(confiance), 3),
        "sources": {d for d, _ in paires},
        "licences": {l for _, l in paires if l},
    }


# --------------------------------------------------------------------------------------------------
# SQLite, gzip, manifeste
# --------------------------------------------------------------------------------------------------

def attribution(publication: str, lecture_ign: str) -> str:
    """Texte de meta.attribution : publication Overture et date (AAAA-MM-JJ, UTC) de lecture des contours IGN."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", lecture_ign):
        raise ValueError("date de lecture des contours IGN attendue au format AAAA-MM-JJ")
    return ATTRIBUTION.format(publication=publication, lecture_ign=lecture_ign)


def date_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def schema_sql() -> list[str]:
    colonnes = ", ".join(f"{nom} {type_}" for nom, type_ in COLONNES_LIEU)
    ordres = [
        "CREATE TABLE meta(cle TEXT PRIMARY KEY, valeur TEXT)",
        f"CREATE TABLE lieu({colonnes})",
    ]
    ordres += [f"CREATE INDEX {nom} ON lieu({cols})" for nom, cols in INDEX_LIEU]
    return ordres


def ecrire_sqlite(chemin: Path, lieux: list[dict], meta: dict[str, str]) -> int:
    """Écrit le fichier du département (schéma exact du format 1), trié par latitude ; retourne le nombre de lieux."""
    if chemin.exists():
        chemin.unlink()
    lieux = sorted(lieux, key=lambda l: (l["lat"], l["lon"], l["nom_norm"], l["gid"]))
    con = sqlite3.connect(chemin)
    try:
        con.execute("PRAGMA journal_mode = OFF")
        con.execute("PRAGMA synchronous = OFF")
        con.execute("PRAGMA page_size = 4096")
        ordres = schema_sql()
        for ordre in ordres[:2]:
            con.execute(ordre)
        con.executemany("INSERT INTO meta(cle, valeur) VALUES (?, ?)", [(c, str(meta[c])) for c in CLES_META])
        con.executemany(
            "INSERT INTO lieu VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (i, l["nom"], l["nom_norm"], l["categorie"], l["base"], l["lat"], l["lon"], l["adresse"], l["commune"],
                 l["cp"], l["marque"], l["confiance"], liste_unique(l["sources"]), liste_unique(l["licences"]))
                for i, l in enumerate(lieux, start=1)
            ),
        )
        for ordre in ordres[2:]:
            con.execute(ordre)
        con.commit()
        con.execute("VACUUM")
        con.execute("PRAGMA journal_mode = DELETE")
    finally:
        con.close()
    return len(lieux)


def compresser(source: Path, cible: Path) -> None:
    """gzip niveau 9, sans nom ni date dans l’en-tête : même contenu, mêmes octets."""
    with open(source, "rb") as entree, open(cible, "wb") as brut:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=9, fileobj=brut, mtime=0) as sortie:
            shutil.copyfileobj(entree, sortie, 1 << 20)


def sha256_fichier(chemin: Path) -> str:
    empreinte = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def nom_fichier(departement: str, publication: str) -> str:
    return f"lieux-{departement}-{publication}.sqlite.gz"


def manifeste(publication: str, genere: str, entrees: dict[str, dict]) -> dict:
    """manifest.json du format 1 ; entrees : département → {fichier, octets, sha256, lieux}."""
    return {
        "format": FORMAT,
        "overture": publication,
        "genere": genere,
        "departements": {
            code: {"fichier": e["fichier"], "octets": int(e["octets"]), "sha256": e["sha256"], "lieux": int(e["lieux"])}
            for code, e in sorted(entrees.items(), key=lambda kv: cle_departement(kv[0]))
        },
    }


def cle_departement(code: str) -> tuple:
    """Ordre INSEE : 01…19, 2A, 2B, 21…95, 971…976."""
    if code in ("2A", "2B"):
        return (20, code)
    return (int(code), "")


def ecrire_json(chemin: Path, donnees: dict) -> None:
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------------------
# Construction
# --------------------------------------------------------------------------------------------------

def construire(args) -> dict:
    debut = time.monotonic()
    genere = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    codes = sorted(args.departements, key=cle_departement)
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    travail = Path(args.travail) if args.travail else Path(tempfile.mkdtemp(prefix="lieux-"))
    travail.mkdir(parents=True, exist_ok=True)

    publication = args.publication or derniere_publication(lire_json(STAC_CATALOGUE))
    journal.info("publication Overture : %s ; %d départements", publication, len(codes))

    contours = telecharger_contours(codes, travail / "contours")
    textes = {code: chemin.read_text(encoding="utf-8") for code, chemin in contours.items()}
    emprises = {code: emprise_geojson(json.loads(texte)) for code, texte in textes.items()}
    journal.info("contours IGN : %d départements, %.1f Mo", len(textes), _octets_http["ign"] / 1e6)

    items = items_stac(publication, "places", "place")
    groupes = grouper_emprises(emprises)
    lectures = [(groupe, fichiers_touchant(items, groupe)) for groupe in groupes]
    nb_fichiers = len({f for _, fs in lectures for f in fs})
    journal.info("fichiers « place » : %d sur %d, en %d lecture(s)", nb_fichiers, len(items), len(lectures))

    if set(codes) != set(DEPARTEMENTS):
        voisins = codes_voisins(groupes, set(codes))
        if voisins:
            textes.update({code: chemin.read_text(encoding="utf-8")
                           for code, chemin in telecharger_contours(voisins, travail / "contours").items()})
            journal.info("départements voisins chargés pour le rattachement (non écrits) : %s", ",".join(voisins))
    lecture_ign = date_utc()  # après le dernier téléchargement de contours

    con = connexion_duckdb(travail / "travail.duckdb", args.threads, args.memoire, travail / "tmp")
    try:
        con.execute("CALL enable_logging('HTTP')")
    except Exception:
        journal.info("journal HTTP de DuckDB indisponible : octets lus non mesurés")

    t = time.monotonic()
    charger_departements(con, textes)
    morceaux = decouper_departements(con)
    journal.info("contours découpés : %d morceaux (%.0f s)", morceaux, time.monotonic() - t)

    t = time.monotonic()
    con.execute("DROP TABLE IF EXISTS lieu")
    for numero, (groupe, fichiers) in enumerate(lectures):
        if not fichiers:
            continue
        requete = sql_lecture_places(fichiers, groupe, args.seuil)
        if numero == 0:
            con.execute("CREATE TABLE lieu AS " + requete)
        else:
            con.execute("INSERT INTO lieu " + requete)
    lus = con.execute("SELECT count(*) FROM lieu").fetchall()[0][0]
    octets_overture = octets_lus_duckdb(con)
    journal.info("lecture Overture : %d lieux dans les emprises (%.0f s, %.1f Mo reçus)",
                 lus, time.monotonic() - t, octets_overture / 1e6)

    t = time.monotonic()
    rattacher(con)
    par_mode = dict(con.execute("SELECT mode, count(*) FROM rattache GROUP BY mode").fetchall())
    journal.info("rattachement : %d par polygone, %d près de la côte (%.0f s)",
                 par_mode.get("polygone", 0), par_mode.get("cote", 0), time.monotonic() - t)

    stats = compter_motifs(con, codes)
    hors_liste = licences_hors_liste(con, codes)
    ecartes = totaux_motifs(stats)
    journal.info("écartés par motif : %s", ", ".join(f"{motif} {nombre}" for motif, nombre in ecartes.items()))
    if ecartes["licence_non_permise"]:
        journal.warning("%d lieux écartés : licence hors liste blanche (%s) ; liste : %s",
                        ecartes["licence_non_permise"], ", ".join(f"{l} {n}" for l, n in hors_liste.items()),
                        ", ".join(LICENCES_PERMISES))

    entrees: dict[str, dict] = {}
    for code in codes:
        t = time.monotonic()
        lignes = con.execute("""SELECT l.gid, l.lon, l.lat, l.nom, l.categorie, l.base, l.confiance, l.adresse, l.commune,
                   l.cp, l.marque, l.ds, l.lic
            FROM lieu l JOIN rattache r USING (gid) WHERE r.code = ? AND l.motif IS NULL""", [code]).fetchall()
        lieux = []
        sans_nom = 0
        for ligne in lignes:
            lieu = preparer_lieu(ligne, code)
            if lieu is None:
                sans_nom += 1
            else:
                lieux.append(lieu)
        lieux, fusions = fusionner(lieux)
        stats[code]["sans_nom"] = stats[code].get("sans_nom", 0) + sans_nom
        stats[code]["garde"] = stats[code].get("garde", 0) - sans_nom
        stats[code]["fusions"] = fusions
        meta = {"format": str(FORMAT), "overture": publication, "departement": code, "genere": genere,
                "attribution": attribution(publication, lecture_ign)}
        brut = travail / f"lieux-{code}.sqlite"
        nombre = ecrire_sqlite(brut, lieux, meta)
        fichier = nom_fichier(code, publication)
        compresser(brut, sortie / fichier)
        stats[code]["octets_sqlite"] = brut.stat().st_size
        brut.unlink()
        entrees[code] = {"fichier": fichier, "octets": (sortie / fichier).stat().st_size,
                         "sha256": sha256_fichier(sortie / fichier), "lieux": nombre}
        journal.info("%s : %d lieux, %d fusions, %.2f Mo compressés (%.0f s)", code, nombre, fusions,
                     entrees[code]["octets"] / 1e6, time.monotonic() - t)
    con.close()

    # Le manifeste en dernier : il n’annonce que des fichiers déjà écrits.
    ecrire_json(sortie / "manifest.json", manifeste(publication, genere, entrees))
    tailles = sorted(e["octets"] for e in entrees.values())
    bilan = {
        "publication": publication,
        "genere": genere,
        "duree_s": round(time.monotonic() - debut),
        "octets_recus": {"overture": octets_overture, "stac": _octets_http["stac"], "ign": _octets_http["ign"]},
        "fichiers_place_lus": nb_fichiers,
        "lieux_lus_emprises": lus,
        "rattachement": par_mode,
        "contours_ign": {"couche": COUCHE_IGN, "lus_le": lecture_ign},
        "lieux": sum(e["lieux"] for e in entrees.values()),
        "ecartes": totaux_motifs(stats),
        "licences_non_permises": hors_liste,
        "octets": {"min": tailles[0], "mediane": tailles[len(tailles) // 2] if len(tailles) % 2 else
                   (tailles[len(tailles) // 2 - 1] + tailles[len(tailles) // 2]) // 2,
                   "max": tailles[-1], "total": sum(tailles)},
        "departements": stats,
    }
    if args.bilan:
        ecrire_json(Path(args.bilan), bilan)
    if not args.travail and not args.garder_travail:
        shutil.rmtree(travail, ignore_errors=True)
    journal.info("terminé : %d lieux, %d fichiers, %.1f Mo au total, %d s", bilan["lieux"], len(entrees),
                 bilan["octets"]["total"] / 1e6, bilan["duree_s"])
    return bilan


def lire_departements(texte: str | None) -> list[str]:
    if not texte:
        return list(DEPARTEMENTS)
    codes = [c.strip().upper() for c in texte.split(",") if c.strip()]
    inconnus = [c for c in codes if c not in DEPARTEMENTS]
    if inconnus:
        raise argparse.ArgumentTypeError("départements inconnus : " + ",".join(inconnus))
    return sorted(set(codes), key=cle_departement)


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description="Construit les fichiers de lieux par département (format 1).")
    parseur.add_argument("--sortie", required=True, help="dossier des fichiers publiés et de manifest.json")
    parseur.add_argument("--departements", type=lire_departements, default=list(DEPARTEMENTS),
                         help="codes INSEE séparés par des virgules (essai court, ex. 13,84) ; défaut : tout le périmètre")
    parseur.add_argument("--publication", help="publication Overture (ex. 2026-11-18.0) ; défaut : la dernière")
    parseur.add_argument("--travail", help="dossier de travail (gardé) ; défaut : dossier temporaire supprimé à la fin")
    parseur.add_argument("--garder-travail", action="store_true")
    parseur.add_argument("--bilan", help="fichier JSON du bilan (comptes, tailles, durée, octets reçus)")
    parseur.add_argument("--seuil", type=float, default=SEUIL_CONFIANCE, help=argparse.SUPPRESS)
    parseur.add_argument("--threads", type=int, default=4)
    parseur.add_argument("--memoire", default="6GB")
    args = parseur.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", stream=sys.stderr)
    construire(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
