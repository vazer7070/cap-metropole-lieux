"""Filtres de la construction : statut, sources, nom, catégorie, licence, confiance ; lecture d’un GeoParquet type
Overture ; comptes du rapport de construction."""

import re
import tempfile
import unittest
from pathlib import Path

import aide
import construire as K

COLONNES = ("statut VARCHAR, ds VARCHAR[], nom VARCHAR, categorie VARCHAR, hier VARCHAR[], confiance DOUBLE, "
            "lic VARCHAR[]")
CDLA = "CDLA-Permissive-2.0"


def motif(con, statut=None, ds=("meta", "Overture"), nom="Le Bar", categorie="bar",
          hier=("food_and_drink", "alcoholic_beverage_venue", "bar"), confiance=0.8, lic=(CDLA, CDLA),
          seuil=K.SEUIL_CONFIANCE):
    con.execute(f"CREATE OR REPLACE TEMP TABLE t({COLONNES})")
    con.execute("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?, ?)",
                [statut, None if ds is None else list(ds), nom, categorie, None if hier is None else list(hier), confiance,
                 None if lic is None else list(lic)])
    return con.execute(f"SELECT {K.sql_motif(seuil)} FROM t").fetchall()[0][0]


class FiltresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = aide.duckdb_spatial()

    def test_lieu_ordinaire_garde(self):
        self.assertIsNone(motif(self.con))
        self.assertIsNone(motif(self.con, statut="open"))

    def test_fermes_exclus(self):
        self.assertEqual(motif(self.con, statut="permanently_closed"), "ferme")
        self.assertEqual(motif(self.con, statut="temporarily_closed"), "ferme")

    def test_brightquery_seul_exclu(self):
        self.assertEqual(motif(self.con, ds=("BrightQuery", "BrightQuery", "Overture")), "brightquery_seul")
        self.assertEqual(motif(self.con, ds=("BrightQuery",)), "brightquery_seul")

    def test_brightquery_avec_autre_source_garde(self):
        self.assertIsNone(motif(self.con, ds=("meta", "BrightQuery", "Overture")))
        self.assertIsNone(motif(self.con, ds=("AllThePlaces", "BrightQuery")))

    def test_sans_source(self):
        self.assertEqual(motif(self.con, ds=("Overture",)), "sans_source")
        self.assertEqual(motif(self.con, ds=None), "sans_source")

    def test_nom_vide_exclu(self):
        self.assertEqual(motif(self.con, nom=None), "sans_nom")
        self.assertEqual(motif(self.con, nom="   "), "sans_nom")

    def test_sans_categorie_exclu(self):
        self.assertEqual(motif(self.con, categorie=None, hier=None), "sans_categorie")

    def test_categories_exclues(self):
        self.assertEqual(motif(self.con, categorie="plumbing", hier=("services_and_business", "home_service", "plumbing")),
                         "categorie_exclue")
        self.assertEqual(motif(self.con, categorie="holiday_rental_home",
                               hier=("lodging", "private_lodging", "holiday_rental_home")), "categorie_exclue")
        # la catégorie elle-même compte, même si la hiérarchie manque
        self.assertEqual(motif(self.con, categorie="sport_league", hier=None), "categorie_exclue")

    def test_exceptions_gardees(self):
        self.assertIsNone(motif(self.con, categorie="sewing_and_alterations",
                                hier=("services_and_business", "home_service", "sewing_and_alterations")))
        self.assertIsNone(motif(self.con, categorie="key_and_locksmith",
                                hier=("services_and_business", "home_service", "key_and_locksmith")))

    def test_seuil_de_confiance(self):
        self.assertEqual(motif(self.con, confiance=0.399), "confiance")
        self.assertIsNone(motif(self.con, confiance=0.40))
        self.assertEqual(motif(self.con, confiance=None), "confiance")
        self.assertEqual(motif(self.con, confiance=0.45, seuil=0.5), "confiance")

    def test_ordre_des_motifs(self):
        self.assertEqual(motif(self.con, statut="permanently_closed", ds=("BrightQuery",), confiance=0.1), "ferme")
        self.assertEqual(motif(self.con, ds=("BrightQuery",), nom=None), "brightquery_seul")
        self.assertEqual(motif(self.con, categorie="plumbing", hier=("home_service", "plumbing"), confiance=0.1),
                         "categorie_exclue")

    def test_listes_coherentes(self):
        self.assertEqual(len(K.CATEGORIES_EXCLUES), len(set(K.CATEGORIES_EXCLUES)))
        self.assertFalse(set(K.CATEGORIES_EXCLUES) & set(K.CATEGORIES_GARDEES))
        self.assertEqual(K.SEUIL_CONFIANCE, 0.40)


class LicencesTest(unittest.TestCase):
    """Liste blanche des licences (D-R20, P9) : un lieu dont une source porte une autre licence est écarté."""

    @classmethod
    def setUpClass(cls):
        cls.con = aide.duckdb_spatial()

    def test_liste_blanche_exacte(self):
        # Même liste, même ordre, que PlacesPack.LICENCES dans l’application : à changer aux deux endroits ensemble.
        self.assertEqual(K.LICENCES_PERMISES, ("CDLA-Permissive-2.0", "Apache-2.0", "CC0-1.0"))

    def test_trois_licences_gardees(self):
        for source, licence in (("meta", "CDLA-Permissive-2.0"), ("Foursquare", "Apache-2.0"),
                                ("AllThePlaces", "CC0-1.0")):
            with self.subTest(licence=licence):
                self.assertIsNone(motif(self.con, ds=(source, "Overture"), lic=(licence, CDLA)))
        self.assertIsNone(motif(self.con, ds=("meta", "Foursquare", "AllThePlaces", "Overture"),
                                lic=(CDLA, "Apache-2.0", "CC0-1.0", CDLA)))

    def test_licence_hors_liste_exclue(self):
        self.assertEqual(motif(self.con, ds=("meta", "OpenStreetMap", "Overture"), lic=(CDLA, "ODbL-1.0", CDLA)),
                         "licence_non_permise")
        self.assertEqual(motif(self.con, ds=("Nouveau", "Overture"), lic=("CC-BY-4.0", CDLA)), "licence_non_permise")
        # identifiant exact : pas de variante de casse ni de nom approché
        self.assertEqual(motif(self.con, ds=("meta", "Overture"), lic=("cdla-permissive-2.0", CDLA)),
                         "licence_non_permise")
        self.assertEqual(motif(self.con, ds=("Foursquare", "Overture"), lic=("Apache 2.0", CDLA)), "licence_non_permise")

    def test_source_sans_licence_exclue(self):
        self.assertEqual(motif(self.con, ds=("meta", "Overture"), lic=(None, CDLA)), "licence_non_permise")

    def test_entree_technique_comptee(self):
        # La contribution d’Overture (confiance) est dans le fichier : sa licence compte aussi.
        self.assertEqual(motif(self.con, ds=("meta", "Overture"), lic=(CDLA, "ODbL-1.0")), "licence_non_permise")

    def test_ordre_avec_les_autres_motifs(self):
        odbl = (CDLA, "ODbL-1.0")
        self.assertEqual(motif(self.con, statut="permanently_closed", lic=odbl), "ferme")
        self.assertEqual(motif(self.con, ds=("BrightQuery", "Overture"), lic=odbl), "brightquery_seul")
        self.assertEqual(motif(self.con, categorie="plumbing", hier=("home_service", "plumbing"), lic=odbl),
                         "categorie_exclue")
        self.assertEqual(motif(self.con, confiance=0.1, lic=odbl), "licence_non_permise")

    def test_motifs_du_rapport_dans_l_ordre_du_filtre(self):
        dans_sql = re.findall(r"THEN '([a-z_]+)'", K.sql_motif())
        self.assertEqual(list(K.MOTIFS), dans_sql)
        self.assertIn("licence_non_permise", K.MOTIFS)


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


class LectureOvertureTest(unittest.TestCase):
    """La requête de lecture réelle, sur un petit GeoParquet au schéma des lieux Overture."""

    def test_lecture_emprise_et_motifs(self):
        con = aide.duckdb_spatial()
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "place.parquet"
            con.execute(f"""COPY (
                SELECT * FROM (VALUES
                  ('a', 5.37, 43.30, 'Le Bar du Port', 'bar', ['food_and_drink', 'bar'], 0.9, 'open',
                   [{{'property': '', 'dataset': 'meta', 'license': 'CDLA-Permissive-2.0'}},
                    {{'property': '/properties/confidence', 'dataset': 'Overture', 'license': 'CDLA-Permissive-2.0'}}]),
                  ('b', 5.38, 43.31, 'SARL Dupont', 'plumbing', ['services_and_business', 'home_service', 'plumbing'], 0.9,
                   NULL, [{{'property': '', 'dataset': 'meta', 'license': 'CDLA-Permissive-2.0'}}]),
                  ('c', 5.39, 43.32, 'Société X', 'bank', ['services_and_business', 'bank'], 0.5, 'open',
                   [{{'property': '', 'dataset': 'BrightQuery', 'license': 'CDLA-Permissive-2.0'}}]),
                  ('d', 7.00, 45.00, 'Hors emprise', 'bar', ['food_and_drink', 'bar'], 0.9, 'open',
                   [{{'property': '', 'dataset': 'meta', 'license': 'CDLA-Permissive-2.0'}}])
                ) v(id, x, y, nom, cat, hier, conf, statut, sources)
            ) TO '{fichier.as_posix()}' (FORMAT parquet)""")
            con.execute(f"""COPY (SELECT id, ST_Point(x, y) AS geometry, conf AS confidence,
                    {{'primary': nom}} AS names, {{'primary': cat, 'hierarchy': hier}} AS taxonomy,
                    hier[1] AS basic_category, statut AS operating_status,
                    [{{'freeform': '1 quai du Port', 'locality': 'Marseille', 'postcode': '13002'}}] AS addresses,
                    {{'names': {{'primary': NULL::VARCHAR}}}} AS brand, sources,
                    {{'xmin': x::FLOAT, 'ymin': y::FLOAT, 'xmax': x::FLOAT, 'ymax': y::FLOAT}} AS bbox
                FROM '{fichier.as_posix()}') TO '{fichier.as_posix()}.2' (FORMAT parquet)""")
            lignes = con.execute(K.sql_lecture_places([f"{fichier.as_posix()}.2"], [5.0, 43.0, 5.5, 43.5],
                                                      K.SEUIL_CONFIANCE) + " ORDER BY gid").fetchall()
        colonnes = ["gid", "lon", "lat", "motif", "nom", "categorie", "base", "confiance", "adresse", "commune", "cp",
                    "marque", "ds", "lic"]
        lignes = [dict(zip(colonnes, l)) for l in lignes]
        self.assertEqual([l["gid"] for l in lignes], ["a", "b", "c"])
        a, b, c = lignes
        self.assertIsNone(a["motif"])
        self.assertEqual((a["nom"], a["categorie"], a["cp"], a["commune"]), ("Le Bar du Port", "bar", "13002", "Marseille"))
        self.assertEqual(a["ds"], ["meta", "Overture"])
        self.assertAlmostEqual(a["lat"], 43.30)
        self.assertEqual(b["motif"], "categorie_exclue")
        self.assertIsNone(b["nom"])
        self.assertEqual(c["motif"], "brightquery_seul")

    def test_licence_hors_liste_exclue_et_comptee(self):
        """Lecture réelle, puis comptes du rapport : le lieu sous ODbL et celui à source sans licence sont écartés
        (motif licence_non_permise) et comptés ; les lieux sous les trois licences permises sont gardés."""
        con = aide.duckdb_spatial()
        tech = ("Overture", CDLA)
        hier = ["food_and_drink", "bar"]
        with tempfile.TemporaryDirectory() as dossier:
            fichier = ecrire_places(con, Path(dossier) / "place.parquet", [
                ("m", 5.37, 43.30, "Bar meta", "bar", hier, 0.9, "open", [("meta", CDLA), tech]),
                ("f", 5.37, 43.31, "Bar Foursquare", "bar", hier, 0.9, "open", [("Foursquare", "Apache-2.0"), tech]),
                ("t", 5.37, 43.32, "Bar ATP", "bar", hier, 0.9, None, [("AllThePlaces", "CC0-1.0"), tech]),
                ("o", 5.38, 43.30, "Bar ODbL", "bar", hier, 0.9, "open", [("meta", CDLA), ("OSM", "ODbL-1.0"), tech]),
                ("n", 5.38, 43.325, "Bar sans licence", "bar", hier, 0.9, "open", [("meta", None), tech]),
                ("z", 5.38, 43.32, "Bar fermé ODbL", "bar", hier, 0.9, "permanently_closed", [("OSM", "ODbL-1.0"), tech]),
            ])
            con.execute("CREATE TABLE lieu AS " + K.sql_lecture_places([fichier], [5.0, 43.0, 5.5, 43.5],
                                                                        K.SEUIL_CONFIANCE))
        motifs = dict(con.execute("SELECT gid, motif FROM lieu").fetchall())
        self.assertEqual(motifs, {"m": None, "f": None, "t": None, "o": "licence_non_permise",
                                  "n": "licence_non_permise", "z": "ferme"})
        # rien d’autre n’est lu pour un lieu écarté (nom, adresse…), sauf ses licences pour le bilan
        self.assertEqual(con.execute("SELECT nom, ds, lic FROM lieu WHERE gid = 'o'").fetchall(),
                         [(None, None, [CDLA, "ODbL-1.0", CDLA])])
        gardes = con.execute("SELECT gid, lon, lat, nom, categorie, base, confiance, adresse, commune, cp, marque, ds, lic "
                             "FROM lieu WHERE motif IS NULL ORDER BY gid").fetchall()
        licences = {ligne[0]: K.preparer_lieu(ligne, "13")["licences"] for ligne in gardes}
        self.assertEqual(licences, {"f": {"Apache-2.0"}, "m": {CDLA}, "t": {"CC0-1.0"}})

        con.execute("CREATE TABLE rattache AS SELECT gid, CASE WHEN lat < 43.315 THEN '13' ELSE '84' END code, "
                    "'polygone' mode FROM lieu")
        stats = K.compter_motifs(con, ["13", "84"])
        self.assertEqual(set(stats["13"]), {"garde", *K.MOTIFS})
        self.assertEqual((stats["13"]["licence_non_permise"], stats["13"]["garde"]), (1, 2))
        self.assertEqual((stats["84"]["licence_non_permise"], stats["84"]["garde"], stats["84"]["ferme"]), (1, 1, 1))
        self.assertEqual(stats["13"]["confiance"], 0)
        totaux = K.totaux_motifs(stats)
        self.assertEqual(list(totaux), list(K.MOTIFS))
        self.assertEqual((totaux["licence_non_permise"], totaux["ferme"]), (2, 1))
        self.assertEqual(K.licences_hors_liste(con, ["13", "84"]), {"(aucune)": 1, "ODbL-1.0": 1})
        self.assertEqual(K.licences_hors_liste(con, ["13"]), {"ODbL-1.0": 1})
        # construction partielle : un voisin chargé pour le rattachement n’entre pas dans le rapport
        self.assertEqual(list(K.compter_motifs(con, ["13"])), ["13"])
        self.assertEqual(K.licences_hors_liste(con, ["01"]), {})


if __name__ == "__main__":
    unittest.main()
