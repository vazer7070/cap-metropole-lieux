"""Fusion des doublons internes (même nom_norm à moins de 30 m) et préparation d’une ligne lue."""

import unittest

from aide import lieu
import construire as K

# 1 m vers le nord ≈ 0,000009° de latitude
M = 1 / 111195.0


class FusionTest(unittest.TestCase):
    def test_meme_nom_proche_fusionne(self):
        a = lieu("a", "Boulangerie du Port", 43.3, 5.37, 0.9, ("meta",), ("CDLA-Permissive-2.0",), adresse="1 quai")
        b = lieu("b", "BOULANGERIE DU PORT !", 43.3 + 20 * M, 5.37, 0.7, ("Foursquare",), ("Apache-2.0",), cp="13002",
                 marque="Marque")
        garde, fusions = K.fusionner([b, a])
        self.assertEqual(fusions, 1)
        self.assertEqual(len(garde), 1)
        g = garde[0]
        self.assertEqual(g["gid"], "a")  # la plus haute confiance est gardée
        self.assertEqual(g["nom"], "Boulangerie du Port")
        self.assertEqual(g["sources"], {"meta", "Foursquare"})
        self.assertEqual(g["licences"], {"CDLA-Permissive-2.0", "Apache-2.0"})
        self.assertEqual((g["adresse"], g["cp"], g["marque"]), ("1 quai", "13002", "Marque"))
        self.assertEqual(g["confiance"], 0.9)

    def test_meme_nom_trop_loin_garde_les_deux(self):
        a = lieu("a", "Pharmacie", 43.3, 5.37)
        b = lieu("b", "Pharmacie", 43.3 + 40 * M, 5.37)
        garde, fusions = K.fusionner([a, b])
        self.assertEqual((len(garde), fusions), (2, 0))

    def test_noms_differents_pas_fusionnes(self):
        a = lieu("a", "Pharmacie du Port", 43.3, 5.37)
        b = lieu("b", "Boulangerie du Port", 43.3 + 2 * M, 5.37)
        self.assertEqual(len(K.fusionner([a, b])[0]), 2)

    def test_pas_d_enchainement(self):
        a = lieu("a", "Tabac", 43.3, 5.37, 0.9)
        b = lieu("b", "Tabac", 43.3 + 25 * M, 5.37, 0.8)
        c = lieu("c", "Tabac", 43.3 + 50 * M, 5.37, 0.7)
        garde, fusions = K.fusionner([c, b, a])
        self.assertEqual(sorted(l["gid"] for l in garde), ["a", "c"])
        self.assertEqual(fusions, 1)

    def test_limite_trente_metres(self):
        a = lieu("a", "Tabac", 43.3, 5.37, 0.9)
        b = lieu("b", "Tabac", 43.3 + 29.5 * M, 5.37, 0.8)
        self.assertEqual(len(K.fusionner([a, b])[0]), 1)

    def test_proches_de_part_et_d_autre_d_une_case(self):
        # deux points à 10 m de part et d’autre d’une limite de la grille interne
        base = 0.0005 * 86600
        a = lieu("a", "Kiosque", base - 5 * M, 5.37)
        b = lieu("b", "Kiosque", base + 5 * M, 5.37)
        self.assertEqual(len(K.fusionner([a, b])[0]), 1)


class PreparationTest(unittest.TestCase):
    def ligne(self, **remplace):
        valeurs = {"gid": "x", "lon": 5.123456789, "lat": 43.987654321, "nom": "  Café  de la Gare ", "categorie": "cafe",
                   "base": "cafe", "confiance": 0.87654, "adresse": " 1  place ", "commune": "Miramas", "cp": "13140",
                   "marque": None, "ds": ["meta", "BrightQuery", "Overture"],
                   "lic": ["CDLA-Permissive-2.0", "CDLA-Permissive-2.0", "CDLA-Permissive-2.0"]}
        valeurs.update(remplace)
        return tuple(valeurs[c] for c in ("gid", "lon", "lat", "nom", "categorie", "base", "confiance", "adresse",
                                          "commune", "cp", "marque", "ds", "lic"))

    def test_preparation(self):
        l = K.preparer_lieu(self.ligne(), "13")
        self.assertEqual(l["nom"], "Café de la Gare")
        self.assertEqual(l["nom_norm"], "cafe de la gare")
        self.assertEqual((l["lat"], l["lon"]), (43.987654, 5.123457))
        self.assertEqual(l["confiance"], 0.877)
        self.assertEqual(l["adresse"], "1 place")
        self.assertEqual(l["sources"], {"meta", "BrightQuery"})  # l’entrée technique « Overture » est retirée
        self.assertEqual(l["licences"], {"CDLA-Permissive-2.0"})

    def test_nom_vide_apres_normalisation(self):
        self.assertIsNone(K.preparer_lieu(self.ligne(nom=" ★ "), "13"))

    def test_licence_par_source(self):
        l = K.preparer_lieu(self.ligne(ds=["Foursquare", "Overture"], lic=["Apache-2.0", "CDLA-Permissive-2.0"]), "13")
        self.assertEqual((l["sources"], l["licences"]), ({"Foursquare"}, {"Apache-2.0"}))
        l = K.preparer_lieu(self.ligne(ds=["AllThePlaces", "Overture"], lic=["CC0-1.0", "CDLA-Permissive-2.0"]), "13")
        self.assertEqual(l["licences"], {"CC0-1.0"})


if __name__ == "__main__":
    unittest.main()
