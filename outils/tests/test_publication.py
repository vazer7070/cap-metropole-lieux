"""Publication : quand reconstruire, quels fichiers retirer, vérification du dossier avant téléversement."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import aide  # noqa: F401
import construire as K
import publier as P


class PublicationTest(unittest.TestCase):
    def test_reconstruire_seulement_si_nouvelle_version(self):
        self.assertFalse(P.a_faire("2026-11-18.0", "2026-11-18.0"))
        self.assertTrue(P.a_faire("2026-11-18.0", "2026-12-16.0"))
        self.assertTrue(P.a_faire("2026-11-18.0", "2026-11-18.1"))
        self.assertFalse(P.a_faire("2026-12-16.0", "2026-11-18.0"))
        self.assertTrue(P.a_faire(None, "2026-11-18.0"))
        self.assertTrue(P.a_faire("2026-11-18.0", "2026-11-18.0", forcer=True))

    def test_retrait_au_dela_d_une_version_de_retard(self):
        noms = ["manifest.json", "lieux-13-2026-10-21.0.sqlite.gz", "lieux-13-2026-11-18.0.sqlite.gz",
                "lieux-13-2026-12-16.0.sqlite.gz", "lieux-2A-2026-09-17.0.sqlite.gz", "lieux-971-2026-10-21.0.sqlite.gz",
                "autre.txt"]
        self.assertEqual(P.assets_a_retirer(noms, "2026-12-16.0"),
                         ["lieux-13-2026-10-21.0.sqlite.gz", "lieux-2A-2026-09-17.0.sqlite.gz",
                          "lieux-971-2026-10-21.0.sqlite.gz"])
        self.assertEqual(P.assets_a_retirer(noms, "2026-11-18.0"), ["lieux-2A-2026-09-17.0.sqlite.gz"])

    def test_premiere_publication_rien_a_retirer(self):
        self.assertEqual(P.assets_a_retirer(["lieux-13-2026-11-18.0.sqlite.gz"], "2026-11-18.0"), [])

    def test_ordre_des_versions(self):
        self.assertLess(P.cle_publication("2026-11-18.2"), P.cle_publication("2026-11-18.10"))

    def test_verification_du_dossier(self):
        dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dossier)
        fichier = dossier / K.nom_fichier("13", "2026-11-18.0")
        fichier.write_bytes(b"contenu")
        entree = {"fichier": fichier.name, "octets": 7, "sha256": K.sha256_fichier(fichier), "lieux": 1}
        K.ecrire_json(dossier / "manifest.json", K.manifeste("2026-11-18.0", "2026-12-07T08:00:00Z", {"13": entree}))
        self.assertEqual(P.verifier_dossier(dossier)["overture"], "2026-11-18.0")
        fichier.write_bytes(b"altere!")
        with self.assertRaises(SystemExit):
            P.verifier_dossier(dossier)

    def test_texte_de_publication_attribue_les_sources(self):
        for mot in ("Overture Maps Foundation", "CDLA-Permissive-2.0", "Apache-2.0", "Foursquare", "CC0-1.0", "IGN"):
            self.assertIn(mot, P.TEXTE)
        self.assertNotIn("@", P.TEXTE)


if __name__ == "__main__":
    unittest.main()
