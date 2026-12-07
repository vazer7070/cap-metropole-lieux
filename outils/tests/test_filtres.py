"""Filtres de la construction : statut, sources, nom, catégorie, confiance ; lecture d’un GeoParquet type Overture."""

import tempfile
import unittest
from pathlib import Path

import aide
import construire as K

COLONNES = "statut VARCHAR, ds VARCHAR[], nom VARCHAR, categorie VARCHAR, hier VARCHAR[], confiance DOUBLE"


def motif(con, statut=None, ds=("meta", "Overture"), nom="Le Bar", categorie="bar",
          hier=("food_and_drink", "alcoholic_beverage_venue", "bar"), confiance=0.8, seuil=K.SEUIL_CONFIANCE):
    con.execute(f"CREATE OR REPLACE TEMP TABLE t({COLONNES})")
    con.execute("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?)",
                [statut, None if ds is None else list(ds), nom, categorie, None if hier is None else list(hier), confiance])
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


if __name__ == "__main__":
    unittest.main()
