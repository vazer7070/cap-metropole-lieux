"""Manifeste du format 1, noms de fichiers, choix de la publication et des fichiers STAC, périmètre."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import aide  # noqa: F401
import construire as K


class ManifesteTest(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier)

    def entree(self, code, contenu):
        fichier = K.nom_fichier(code, "2026-11-18.0")
        (self.dossier / fichier).write_bytes(contenu)
        return {"fichier": fichier, "octets": len(contenu), "sha256": K.sha256_fichier(self.dossier / fichier),
                "lieux": len(contenu)}

    def test_cles_exactes_et_ordre_insee(self):
        entrees = {code: self.entree(code, code.encode() * 3) for code in ("971", "2B", "13", "2A", "01", "95")}
        m = K.manifeste("2026-11-18.0", "2026-12-07T08:00:00Z", entrees)
        self.assertEqual(list(m), ["format", "overture", "genere", "departements"])
        self.assertEqual(m["format"], 1)
        self.assertEqual(m["overture"], "2026-11-18.0")
        self.assertEqual(list(m["departements"]), ["01", "13", "2A", "2B", "95", "971"])
        for code, e in m["departements"].items():
            self.assertEqual(list(e), ["fichier", "octets", "sha256", "lieux"])
            chemin = self.dossier / e["fichier"]
            self.assertEqual(e["octets"], chemin.stat().st_size)
            self.assertEqual(e["sha256"], K.sha256_fichier(chemin))
            self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")

    def test_json_ecrit(self):
        m = K.manifeste("2026-11-18.0", "2026-12-07T08:00:00Z", {"13": self.entree("13", b"abc")})
        K.ecrire_json(self.dossier / "manifest.json", m)
        self.assertEqual(json.loads((self.dossier / "manifest.json").read_text(encoding="utf-8")), m)

    def test_nom_fichier(self):
        self.assertEqual(K.nom_fichier("2A", "2026-11-18.0"), "lieux-2A-2026-11-18.0.sqlite.gz")
        self.assertEqual(K.nom_fichier("971", "2026-11-18.0"), "lieux-971-2026-11-18.0.sqlite.gz")


class StacTest(unittest.TestCase):
    def test_derniere_publication(self):
        catalogue = {"latest": "2026-11-18.0", "links": []}
        self.assertEqual(K.derniere_publication(catalogue), "2026-11-18.0")
        catalogue = {"links": [
            {"rel": "child", "href": "https://stac.overturemaps.org/2026-10-21.0/catalog.json"},
            {"rel": "child", "href": "https://stac.overturemaps.org/2026-11-18.0/catalog.json", "latest": True}]}
        self.assertEqual(K.derniere_publication(catalogue), "2026-11-18.0")
        with self.assertRaises(ValueError):
            K.derniere_publication({"latest": "../x", "links": []})

    def test_fichiers_touchant_le_perimetre(self):
        items = [{"bbox": [-1.27, 40.76, 4.5, 60.86], "url": "u7"}, {"bbox": [4.5, 42.56, 35.32, 47.75], "url": "u9"},
                 {"bbox": [-180, -85, -74.87, 28.45], "url": "u0"}]
        self.assertEqual(K.fichiers_touchant(items, [4.23, 43.15, 5.82, 44.43]), ["u7", "u9"])

    def test_groupes_de_lecture(self):
        emprises = {"13": [4.23, 43.15, 5.82, 43.93], "84": [4.64, 43.66, 5.76, 44.43], "974": [55.2, -21.4, 55.84, -20.87]}
        self.assertEqual(K.grouper_emprises(emprises), [[4.23, 43.15, 5.82, 44.43], [55.2, -21.4, 55.84, -20.87]])


class PerimetreTest(unittest.TestCase):
    def test_departements_de_l_application(self):
        self.assertEqual(len(K.DEPARTEMENTS), 101)
        self.assertIn("2A", K.DEPARTEMENTS)
        self.assertNotIn("20", K.DEPARTEMENTS)
        self.assertNotIn("975", K.DEPARTEMENTS)
        self.assertEqual(list(K.DEPARTEMENTS), sorted(K.DEPARTEMENTS, key=K.cle_departement))

    def test_option_departements(self):
        self.assertEqual(K.lire_departements("84, 13,2a"), ["13", "2A", "84"])
        self.assertEqual(len(K.lire_departements(None)), 101)
        with self.assertRaises(Exception):
            K.lire_departements("13,99")


if __name__ == "__main__":
    unittest.main()
