"""Fichier SQLite du format 1 : schéma exact, index, méta ; lecture du fichier compressé avec sqlite3 seul."""

import gzip
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from aide import lieu
import construire as K

META = {"format": "1", "overture": "2026-11-18.0", "departement": "13", "genere": "2026-12-07T08:00:00Z",
        "attribution": "Overture Maps Foundation"}


def lieux_types():
    return [
        lieu("c", "Gare de Miramas", 43.5805, 4.9995, 0.96, categorie="train_station", commune="Miramas", cp="13140"),
        lieu("a", "Boulangerie du Port", 43.2950, 5.3740, 0.91, ("meta", "Foursquare"), ("CDLA-Permissive-2.0", "Apache-2.0")),
        lieu("b", "Pharmacie", 43.3000, 5.3800, 0.55, ("AllThePlaces",), ("CC0-1.0",), base="health_care", marque="X",
             categorie="pharmacy"),
    ]


class SqliteTest(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier)
        self.chemin = self.dossier / "lieux-13.sqlite"
        self.nombre = K.ecrire_sqlite(self.chemin, lieux_types(), META)

    def test_schema_exact(self):
        con = sqlite3.connect(self.chemin)
        info = [(r[1], r[2], r[3], r[5]) for r in con.execute("PRAGMA table_info(lieu)")]
        self.assertEqual(info, [
            ("id", "INTEGER", 0, 1), ("nom", "TEXT", 1, 0), ("nom_norm", "TEXT", 1, 0), ("categorie", "TEXT", 1, 0),
            ("base", "TEXT", 0, 0), ("lat", "REAL", 1, 0), ("lon", "REAL", 1, 0), ("adresse", "TEXT", 0, 0),
            ("commune", "TEXT", 0, 0), ("cp", "TEXT", 0, 0), ("marque", "TEXT", 0, 0), ("confiance", "REAL", 0, 0),
            ("sources", "TEXT", 0, 0), ("licences", "TEXT", 0, 0)])
        meta = [(r[1], r[2], r[5]) for r in con.execute("PRAGMA table_info(meta)")]
        self.assertEqual(meta, [("cle", "TEXT", 1), ("valeur", "TEXT", 0)])
        tables = sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))
        self.assertEqual(tables, ["lieu", "meta"])

    def test_index(self):
        con = sqlite3.connect(self.chemin)
        index = {}
        for nom, sql in con.execute("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'lieu'"):
            index[nom] = [r[2] for r in con.execute(f"PRAGMA index_info({nom})")]
        self.assertEqual(index, {"idx_lieu_lat": ["lat"], "idx_lieu_categorie_lat": ["categorie", "lat"],
                                 "idx_lieu_nom_norm": ["nom_norm"]})

    def test_meta(self):
        con = sqlite3.connect(self.chemin)
        self.assertEqual(dict(con.execute("SELECT cle, valeur FROM meta")), META)

    def test_lignes_triees_par_latitude(self):
        con = sqlite3.connect(self.chemin)
        lignes = con.execute("SELECT id, nom, lat, sources, licences FROM lieu ORDER BY id").fetchall()
        self.assertEqual(self.nombre, 3)
        self.assertEqual([l[0] for l in lignes], [1, 2, 3])
        self.assertEqual([l[2] for l in lignes], sorted(l[2] for l in lignes))
        self.assertEqual(lignes[0][3:], ("Foursquare,meta", "Apache-2.0,CDLA-Permissive-2.0"))

    def test_fichier_compact_et_lisible_partout(self):
        entete = self.chemin.read_bytes()[:100]
        self.assertEqual(entete[:16], b"SQLite format 3\x00")
        self.assertEqual((entete[18], entete[19]), (1, 1))  # journal classique, pas WAL
        self.assertEqual(int.from_bytes(entete[16:18], "big"), 4096)
        con = sqlite3.connect(self.chemin)
        self.assertEqual(con.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(con.execute("PRAGMA freelist_count").fetchall(), [(0,)])
        self.assertFalse(Path(str(self.chemin) + "-journal").exists())

    def test_lecture_du_fichier_compresse_par_sqlite3_seul(self):
        gz = self.dossier / "lieux-13-2026-11-18.0.sqlite.gz"
        K.compresser(self.chemin, gz)
        brut = self.dossier / "lu.sqlite"
        with gzip.open(gz, "rb") as entree, open(brut, "wb") as sortie:
            shutil.copyfileobj(entree, sortie)
        con = sqlite3.connect(f"file:{brut}?mode=ro", uri=True)
        lignes = con.execute("SELECT nom, categorie, cp FROM lieu WHERE nom_norm LIKE ? ORDER BY id",
                             ("gare%",)).fetchall()
        self.assertEqual(lignes, [("Gare de Miramas", "train_station", "13140")])
        proches = con.execute("SELECT count(*) FROM lieu WHERE lat BETWEEN ? AND ? AND categorie = ?",
                              (43.29, 43.31, "bakery")).fetchall()
        self.assertEqual(proches, [(1,)])
        self.assertEqual(con.execute("SELECT valeur FROM meta WHERE cle = 'format'").fetchall(), [("1",)])

    def test_compression_reproductible(self):
        a, b = self.dossier / "a.gz", self.dossier / "b.gz"
        K.compresser(self.chemin, a)
        K.compresser(self.chemin, b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertEqual(a.read_bytes()[4:8], b"\x00\x00\x00\x00")  # pas de date dans l’en-tête gzip


if __name__ == "__main__":
    unittest.main()
