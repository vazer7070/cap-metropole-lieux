"""Normalisation des noms (nom_norm du format 1), des textes et des codes postaux."""

import unittest

import aide  # noqa: F401
import construire as K


class NomNormTest(unittest.TestCase):
    def test_accents_et_majuscules(self):
        self.assertEqual(K.normaliser_nom("Épicerie Fine À Côté"), "epicerie fine a cote")
        self.assertEqual(K.normaliser_nom("ÇA PÈSE"), "ca pese")

    def test_ligatures(self):
        self.assertEqual(K.normaliser_nom("Cœur de Bœuf"), "coeur de boeuf")
        self.assertEqual(K.normaliser_nom("ŒUVRE Æsop Straße"), "oeuvre aesop strasse")

    def test_ponctuation_devient_espace(self):
        self.assertEqual(K.normaliser_nom("L'Atelier – Café!"), "l atelier cafe")
        self.assertEqual(K.normaliser_nom("Boulangerie d’Antan"), "boulangerie d antan")
        self.assertEqual(K.normaliser_nom("Saint-Rémy-de-Provence"), "saint remy de provence")
        self.assertEqual(K.normaliser_nom("A.B.C. (Marseille) & co."), "a b c marseille co")

    def test_espaces_simples(self):
        self.assertEqual(K.normaliser_nom("  Le   Bar\t\nDu  Port  "), "le bar du port")

    def test_chiffres_gardes_symboles_retires(self):
        self.assertEqual(K.normaliser_nom("Le 7ème Art"), "le 7eme art")
        self.assertEqual(K.normaliser_nom("🚕 Taxi n°1 ★"), "taxi n 1")

    def test_autres_ecritures_gardees(self):
        self.assertEqual(K.normaliser_nom("Ресторан Москва"), "ресторан москва")

    def test_vide(self):
        self.assertEqual(K.normaliser_nom(None), "")
        self.assertEqual(K.normaliser_nom(""), "")
        self.assertEqual(K.normaliser_nom(" – !! "), "")

    def test_idempotent(self):
        for texte in ("L’Œil de Bœuf", "Café-Bar « Le Zinc »", "ÉCOLE  N°3"):
            une = K.normaliser_nom(texte)
            self.assertEqual(K.normaliser_nom(une), une)


class TexteTest(unittest.TestCase):
    def test_nettoyer_texte(self):
        self.assertEqual(K.nettoyer_texte("  12  rue\tde la Paix \n"), "12 rue de la Paix")
        self.assertIsNone(K.nettoyer_texte("   "))
        self.assertIsNone(K.nettoyer_texte(None))
        self.assertEqual(K.nettoyer_texte("a b​c"), "a b c")

    def test_liste_unique(self):
        self.assertEqual(K.liste_unique(["meta", "Foursquare", "meta", None, " "]), "Foursquare,meta")
        self.assertIsNone(K.liste_unique([]))


class CodePostalTest(unittest.TestCase):
    def test_cp_valides(self):
        self.assertEqual(K.nettoyer_cp("13001"), "13001")
        self.assertEqual(K.nettoyer_cp("13190 "), "13190")

    def test_cp_a_quatre_chiffres(self):
        self.assertEqual(K.nettoyer_cp("4100", "04"), "04100")
        self.assertIsNone(K.nettoyer_cp("4100", "13"))

    def test_cp_invalides(self):
        for cp in ("", "<<not-applicable>>", "13", "F-13001", None):
            self.assertIsNone(K.nettoyer_cp(cp), cp)

    def test_departement_du_cp(self):
        attendus = {"13001": "13", "01000": "01", "20000": "2A", "20169": "2A", "20200": "2B", "20600": "2B",
                    "97100": "971", "97200": "972", "97300": "973", "97400": "974", "97600": "976"}
        for cp, dep in attendus.items():
            self.assertEqual(K.departement_du_cp(cp), dep, cp)
        self.assertIsNone(K.departement_du_cp("1300"))
        self.assertIsNone(K.departement_du_cp(None))

    def test_meme_regle_en_sql(self):
        con = aide.duckdb_spatial()
        cas = ["13001", "4100", "20000", "20200", "97600", "98000", "<<not-applicable>>", "", "75 001", None]
        con.execute("CREATE TABLE t(cp VARCHAR)")
        con.executemany("INSERT INTO t VALUES (?)", [[cp] for cp in cas])
        for cp, dep in con.execute(f"SELECT cp, {K.sql_cp_departement('cp')} FROM t").fetchall():
            self.assertEqual(dep, K.departement_du_cp(K.nettoyer_cp(cp)), cp)

if __name__ == "__main__":
    unittest.main()
