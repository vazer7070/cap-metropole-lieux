"""Rattachement d’un lieu à son département par polygone, limite commune et repli près de la côte."""

import json
import unittest

import aide
import construire as K

M_LAT = 1 / 111195.0  # 1 m en latitude


def carre(xmin, ymin, xmax, ymax):
    return json.dumps({"type": "Polygon", "coordinates": [[[xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax],
                                                           [xmin, ymin]]]})


class RattachementTest(unittest.TestCase):
    """Deux départements fictifs « 13 » (sud) et « 84 » (nord) partagent la limite y = 43,5."""

    @classmethod
    def setUpClass(cls):
        cls.con = aide.duckdb_spatial()
        K.charger_departements(cls.con, {"13": carre(5.0, 43.0, 5.5, 43.5), "84": carre(5.0, 43.5, 5.5, 44.0)})
        cls.morceaux = K.decouper_departements(cls.con, pas=0.1)
        cls.con.execute("CREATE TABLE lieu(gid VARCHAR, lon DOUBLE, lat DOUBLE, motif VARCHAR, cp VARCHAR)")
        lieux = [
            ("sud_limite", 5.25, 43.5 - 3 * M_LAT, None, None),    # 3 m au sud de la limite
            ("nord_limite", 5.25, 43.5 + 3 * M_LAT, None, None),   # 3 m au nord
            ("sur_limite", 5.25, 43.5, None, None),                # exactement sur la limite commune
            ("coin_grille", 5.2, 43.3, None, None),                # coin de quatre morceaux de la grille
            ("dedans_84", 5.33, 43.77, "confiance", None),         # exclu, mais rattaché (pour les comptes)
            ("cote_13", 5.5 + 0.004, 43.25, None, "13002"),        # ≈ 320 m à l’est, code postal du 13
            ("cote_cp_autre", 5.5 + 0.004, 43.26, None, "30000"),  # même distance, code postal d’ailleurs
            ("cote_sans_cp", 5.5 + 0.004, 43.27, None, None),
            ("cote_trop_loin", 5.5 + 0.02, 43.28, None, "13002"),  # ≈ 1,6 km
            ("cote_exclu", 5.5 + 0.004, 43.29, "ferme", "13002"),  # exclu : pas de repli
            ("etranger", 7.42, 43.73, None, "98000"),
        ]
        cls.con.executemany("INSERT INTO lieu VALUES (?, ?, ?, ?, ?)", lieux)
        K.rattacher(cls.con)
        cls.resultat = {gid: (code, mode) for gid, code, mode in
                        cls.con.execute("SELECT gid, code, mode FROM rattache").fetchall()}

    def test_decoupage_conserve_la_surface(self):
        self.assertGreater(self.morceaux, 2)
        for code in ("13", "84"):
            surface = self.con.execute("SELECT sum(ST_Area(geom)) FROM piece WHERE code = ?", [code]).fetchall()[0][0]
            self.assertAlmostEqual(surface, 0.25, places=9)

    def test_de_part_et_d_autre_de_la_limite(self):
        self.assertEqual(self.resultat["sud_limite"], ("13", "polygone"))
        self.assertEqual(self.resultat["nord_limite"], ("84", "polygone"))

    def test_point_sur_la_limite_un_seul_departement(self):
        self.assertEqual(self.resultat["sur_limite"], ("13", "polygone"))
        n = self.con.execute("SELECT count(*) FROM rattache WHERE gid = 'sur_limite'").fetchall()[0][0]
        self.assertEqual(n, 1)

    def test_coin_de_grille_une_seule_ligne(self):
        self.assertEqual(self.resultat["coin_grille"], ("13", "polygone"))
        n = self.con.execute("SELECT count(*) FROM rattache WHERE gid = 'coin_grille'").fetchall()[0][0]
        self.assertEqual(n, 1)

    def test_lieu_exclu_rattache_par_polygone(self):
        self.assertEqual(self.resultat["dedans_84"], ("84", "polygone"))

    def test_repli_cote_avec_code_postal_concordant(self):
        self.assertEqual(self.resultat["cote_13"], ("13", "cote"))
        for gid in ("cote_cp_autre", "cote_sans_cp", "cote_trop_loin", "cote_exclu", "etranger"):
            self.assertNotIn(gid, self.resultat)


class VoisinTest(unittest.TestCase):
    """Construction partielle : un lieu situé chez un voisin lui revient si ce voisin est chargé."""

    def rattache(self, contours):
        con = aide.duckdb_spatial()
        K.charger_departements(con, contours)
        K.decouper_departements(con, pas=0.1)
        con.execute("CREATE TABLE lieu(gid VARCHAR, lon DOUBLE, lat DOUBLE, motif VARCHAR, cp VARCHAR)")
        # ≈ 300 m au nord de la limite 84/26, mais code postal du 84 (cas de Valréas, Bollène, Les Angles…)
        con.execute("INSERT INTO lieu VALUES ('chez_voisin', 5.25, 44.0027, NULL, '84110')")
        K.rattacher(con)
        return con.execute("SELECT code, mode FROM rattache").fetchall()

    def test_voisin_charge_gagne_par_polygone(self):
        resultat = self.rattache({"84": carre(5.0, 43.5, 5.5, 44.0), "26": carre(5.0, 44.0, 5.5, 44.5)})
        self.assertEqual(resultat, [("26", "polygone")])

    def test_sans_voisin_le_repli_le_prendrait(self):
        self.assertEqual(self.rattache({"84": carre(5.0, 43.5, 5.5, 44.0)}), [("84", "cote")])

    def test_filtre_emprise_ign(self):
        self.assertEqual(K.filtre_emprise_ign([4.6, 43.1, 5.8, 44.5]), "BBOX(geometrie,4.6,43.1,5.8,44.5,'CRS:84')")


if __name__ == "__main__":
    unittest.main()
