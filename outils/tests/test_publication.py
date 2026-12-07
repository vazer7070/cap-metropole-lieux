"""Publication : quand reconstruire, quels fichiers retirer, vérification du dossier avant téléversement, textes des
licences joints et ordre des envois (commande gh simulée)."""

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_texte_de_publication_nomme_les_textes_joints(self):
        for licence in K.LICENCES_PERMISES:
            self.assertIn(f"{licence}.txt", P.TEXTE)

    def test_textes_des_licences_ne_sont_jamais_retires(self):
        noms = ["CDLA-Permissive-2.0.txt", "Apache-2.0.txt", "CC0-1.0.txt", "lieux-13-2026-10-21.0.sqlite.gz",
                "lieux-13-2026-11-18.0.sqlite.gz"]
        self.assertEqual(P.assets_a_retirer(noms, "2026-12-16.0"), ["lieux-13-2026-10-21.0.sqlite.gz"])


# Empreintes des textes ajoutés le 2026-12-07 (provenance : DONNEES-LICENCES.md). Un texte de licence ne se modifie
# pas : une empreinte différente signale une retouche à refaire depuis la source.
EMPREINTES_LICENCES = {
    "CDLA-Permissive-2.0": "4531a67d443284d93ffed0803df5b10634aff21c3d77e381f2d48af01d875868",
    "Apache-2.0": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "CC0-1.0": "a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499",
}
PREMIERES_LIGNES = {
    "CDLA-Permissive-2.0": "Community Data License Agreement - Permissive - Version 2.0",
    "Apache-2.0": "Apache License",
    "CC0-1.0": "Creative Commons Legal Code",
}


class TextesDesLicencesTest(unittest.TestCase):
    def test_un_texte_par_licence_permise(self):
        textes = P.textes_licences()
        self.assertEqual([t.name for t in textes], [f"{licence}.txt" for licence in K.LICENCES_PERMISES])
        self.assertEqual(sorted(EMPREINTES_LICENCES), sorted(K.LICENCES_PERMISES))
        for licence, chemin in zip(K.LICENCES_PERMISES, textes):
            with self.subTest(licence=licence):
                texte = chemin.read_text(encoding="ascii")
                self.assertEqual(texte.strip().splitlines()[0].strip(), PREMIERES_LIGNES[licence])
                self.assertEqual(K.sha256_fichier(chemin), EMPREINTES_LICENCES[licence])

    def test_clauses_attendues(self):
        cdla = (P.DOSSIER_LICENCES / "CDLA-Permissive-2.0.txt").read_text(encoding="ascii")
        self.assertIn("makes available the text of this agreement with the shared Data", cdla)
        apache = (P.DOSSIER_LICENCES / "Apache-2.0.txt").read_text(encoding="ascii")
        self.assertIn("You must give any other recipients of the Work or", apache)

    def test_texte_manquant_arrete_la_publication(self):
        dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dossier)
        for licence in K.LICENCES_PERMISES[:-1]:
            shutil.copy(P.DOSSIER_LICENCES / f"{licence}.txt", dossier)
        with self.assertRaises(SystemExit):
            P.textes_licences(dossier)
        (dossier / f"{K.LICENCES_PERMISES[-1]}.txt").write_text("", encoding="ascii")
        with self.assertRaises(SystemExit):
            P.textes_licences(dossier)


class OrdreDePublicationTest(unittest.TestCase):
    """publier() avec une commande gh simulée : aucun appel réseau."""

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dossier)
        entrees = {}
        for code in ("13", "84"):
            fichier = self.dossier / K.nom_fichier(code, "2026-12-16.0")
            fichier.write_bytes(code.encode())
            entrees[code] = {"fichier": fichier.name, "octets": 2, "sha256": K.sha256_fichier(fichier), "lieux": 1}
        K.ecrire_json(self.dossier / "manifest.json", K.manifeste("2026-12-16.0", "2026-12-17T05:30:00Z", entrees))
        self.appels = []
        self.corps = P.TEXTE
        self.assets = ["manifest.json", "CDLA-Permissive-2.0.txt", "Apache-2.0.txt", "CC0-1.0.txt",
                       "lieux-13-2026-10-21.0.sqlite.gz", "lieux-13-2026-11-18.0.sqlite.gz",
                       "lieux-13-2026-12-16.0.sqlite.gz", "lieux-84-2026-12-16.0.sqlite.gz"]

    def gh(self, *arguments, entree=None):
        self.appels.append((arguments, entree))
        if arguments[:2] == ("api", "repos/vazer7070/cap-metropole-lieux/releases/tags/lieux"):
            return json.dumps({"id": 7, "body": self.corps})
        if arguments[0] == "api" and "--paginate" in arguments:
            return "\n".join(json.dumps({"id": i, "name": n, "size": 1}) for i, n in enumerate(self.assets))
        return "{}"

    def publier(self):
        with mock.patch.object(P, "gh", side_effect=self.gh), mock.patch("sys.stderr", new_callable=io.StringIO):
            P.publier(self.dossier, "vazer7070/cap-metropole-lieux", "lieux")
        return [a for a, _ in self.appels]

    def test_licences_puis_fichiers_puis_manifeste(self):
        appels = self.publier()
        envois = [a[3:a.index("--clobber")] for a in appels if a[:2] == ("release", "upload")]
        noms = [[Path(f).name for f in envoi] for envoi in envois]
        self.assertEqual(noms, [["CDLA-Permissive-2.0.txt", "Apache-2.0.txt", "CC0-1.0.txt"],
                                ["lieux-13-2026-12-16.0.sqlite.gz", "lieux-84-2026-12-16.0.sqlite.gz"],
                                ["manifest.json"]])
        self.assertEqual(Path(envois[0][0]).parent, P.DOSSIER_LICENCES)
        retraits = [a[3] for a in appels if a[:3] == ("api", "-X", "DELETE")]
        self.assertEqual(retraits, ["repos/vazer7070/cap-metropole-lieux/releases/assets/4"])  # 2026-10-21 seul
        self.assertFalse([a for a in appels if "PATCH" in a])

    def test_texte_de_la_publication_remis_a_jour(self):
        self.corps = "ancien texte"
        self.publier()
        patchs = [(a, e) for a, e in self.appels if a[:3] == ("api", "-X", "PATCH")]
        self.assertEqual(len(patchs), 1)
        self.assertEqual(patchs[0][0][3], "repos/vazer7070/cap-metropole-lieux/releases/7")
        self.assertEqual(json.loads(patchs[0][1]), {"body": P.TEXTE})
        premier_envoi = next(i for i, (a, _) in enumerate(self.appels) if a[:2] == ("release", "upload"))
        self.assertLess(self.appels.index(patchs[0]), premier_envoi)

    def test_texte_de_licence_manquant_rien_n_est_envoye(self):
        vide = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, vide)
        with mock.patch.object(P, "gh", side_effect=self.gh), self.assertRaises(SystemExit):
            P.publier(self.dossier, "vazer7070/cap-metropole-lieux", "lieux", licences=vide)
        self.assertEqual(self.appels, [])


if __name__ == "__main__":
    unittest.main()
