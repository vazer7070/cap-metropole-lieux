"""Construction d’un petit département fictif, hors ligne : contours IGN, catalogue STAC et fichier Overture remplacés
par des fichiers locaux, tout appel réseau refusé. Vérifie le bilan (motifs, licences hors liste, contours IGN), le
fichier écrit (lieux gardés, licences) et meta.attribution (date de lecture des contours)."""

import argparse
import gzip
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aide
import construire as K

CDLA = "CDLA-Permissive-2.0"
CARRE = {"type": "Polygon", "coordinates": [[[5.0, 43.0], [5.5, 43.0], [5.5, 43.5], [5.0, 43.5], [5.0, 43.0]]]}
PUBLICATION = "2026-12-16.0"


class AttributionTest(unittest.TestCase):
    def test_date_de_lecture_des_contours_ign(self):
        texte = K.attribution(PUBLICATION, "2026-12-17")
        self.assertIn("publication 2026-12-16.0", texte)
        self.assertIn("IGN, ADMIN EXPRESS COG (contours lus le 2026-12-17), Licence Ouverte 2.0.", texte)
        for licence in K.LICENCES_PERMISES:
            self.assertIn(licence, texte)
        self.assertIn("Foursquare", texte)
        self.assertNotIn("{", texte)

    def test_date_mal_formee_refusee(self):
        for date in ("17/12/2026", "", "2026-12-17T05:30:00Z"):
            with self.subTest(date=date), self.assertRaises(ValueError):
                K.attribution(PUBLICATION, date)


class ConstructionHorsLigneTest(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier)
        tech = ("Overture", CDLA)
        hier = ["food_and_drink", "bar"]
        con = aide.duckdb_spatial()
        self.parquet = aide.ecrire_places(con, self.dossier / "place.parquet", [
            ("m", 5.37, 43.30, "Bar meta", "bar", hier, 0.9, "open", [("meta", CDLA), tech]),
            ("f", 5.37, 43.31, "Bar Foursquare", "bar", hier, 0.9, "open", [("Foursquare", "Apache-2.0"), tech]),
            ("t", 5.37, 43.32, "Bar ATP", "bar", hier, 0.9, None, [("AllThePlaces", "CC0-1.0"), tech]),
            ("o", 5.38, 43.30, "Bar ODbL", "bar", hier, 0.9, "open", [("meta", CDLA), ("OSM", "ODbL-1.0"), tech]),
            ("n", 5.38, 43.31, "Bar sans licence", "bar", hier, 0.9, "open", [("meta", None), tech]),
            ("z", 5.38, 43.32, "Bar fermé ODbL", "bar", hier, 0.9, "permanently_closed", [("OSM", "ODbL-1.0"), tech]),
        ])
        con.close()

    @staticmethod
    def contours(codes, dossier):
        dossier.mkdir(parents=True, exist_ok=True)
        chemins = {}
        for code in codes:
            chemins[code] = dossier / f"{code}.geojson"
            chemins[code].write_text(json.dumps(CARRE), encoding="utf-8")
        return chemins

    def construire(self):
        args = argparse.Namespace(
            departements=["13"], sortie=str(self.dossier / "sortie"), travail=str(self.dossier / "travail"),
            garder_travail=False, publication=PUBLICATION, seuil=K.SEUIL_CONFIANCE, threads=2, memoire="1GB",
            bilan=str(self.dossier / "bilan.json"))
        items = [{"bbox": [5.0, 43.0, 5.5, 43.5], "url": self.parquet}]
        with mock.patch.object(K, "telecharger_contours", side_effect=self.contours), \
                mock.patch.object(K, "items_stac", return_value=items), \
                mock.patch.object(K, "codes_voisins", return_value=[]), \
                mock.patch.object(K, "date_utc", return_value="2026-12-17"), \
                mock.patch.object(K, "lire_url", side_effect=AssertionError("aucun appel réseau attendu")), \
                self.assertLogs("lieux", level="INFO") as journal:
            bilan = K.construire(args)
        return bilan, journal.output

    def test_bilan_fichier_et_attribution(self):
        bilan, journal = self.construire()
        self.assertEqual(json.loads((self.dossier / "bilan.json").read_text(encoding="utf-8")), bilan)

        # lieux hors liste écartés et comptés ; le lieu fermé reste compté comme fermé
        self.assertEqual(bilan["lieux"], 3)
        self.assertEqual((bilan["ecartes"]["licence_non_permise"], bilan["ecartes"]["ferme"]), (2, 1))
        self.assertEqual(list(bilan["ecartes"]), list(K.MOTIFS))
        self.assertEqual(bilan["licences_non_permises"], {"(aucune)": 1, "ODbL-1.0": 1})
        self.assertEqual((bilan["departements"]["13"]["licence_non_permise"], bilan["departements"]["13"]["garde"]),
                         (2, 3))
        alertes = [ligne for ligne in journal if ligne.startswith("WARNING")]
        self.assertEqual(len(alertes), 1)
        self.assertIn("2 lieux écartés : licence hors liste blanche ((aucune) 1, ODbL-1.0 1)", alertes[0])
        self.assertEqual(bilan["contours_ign"], {"couche": K.COUCHE_IGN, "lus_le": "2026-12-17"})

        # fichier publié : seuls les lieux gardés, sous les trois licences permises
        manif = json.loads((self.dossier / "sortie" / "manifest.json").read_text(encoding="utf-8"))
        gz = self.dossier / "sortie" / manif["departements"]["13"]["fichier"]
        brut = self.dossier / "lu.sqlite"
        with gzip.open(gz, "rb") as entree, open(brut, "wb") as sortie:
            shutil.copyfileobj(entree, sortie)
        con = sqlite3.connect(f"file:{brut}?mode=ro", uri=True)
        self.addCleanup(con.close)
        lignes = con.execute("SELECT nom, sources, licences FROM lieu ORDER BY nom").fetchall()
        self.assertEqual(lignes, [("Bar ATP", "AllThePlaces", "CC0-1.0"), ("Bar Foursquare", "Foursquare", "Apache-2.0"),
                                  ("Bar meta", "meta", CDLA)])
        meta = dict(con.execute("SELECT cle, valeur FROM meta").fetchall())
        self.assertEqual(meta["attribution"], K.attribution(PUBLICATION, "2026-12-17"))
        self.assertIn("(contours lus le 2026-12-17)", meta["attribution"])


if __name__ == "__main__":
    unittest.main()
