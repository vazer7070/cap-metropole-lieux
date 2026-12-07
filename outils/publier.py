#!/usr/bin/env python3
"""Publication des fichiers de lieux sur la publication GitHub à étiquette fixe « lieux ».

  etat     : compare la dernière publication Overture à celle du manifeste publié ; dit s’il faut reconstruire.
  publier  : téléverse les textes des licences (dossier licences/), les fichiers des départements, puis
             manifest.json EN DERNIER, puis retire les fichiers de plus d’une version de retard (la version
             précédente reste jusqu’à la suivante, soit un mois environ). Le texte de la publication est remis à jour.

Les appels à GitHub passent par la commande gh (GH_TOKEN dans l’action). Aucune donnée de lieu n’est journalisée.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import construire  # noqa: E402

DEPOT = "vazer7070/cap-metropole-lieux"
ETIQUETTE = "lieux"
TITRE = "Lieux par département"
# Textes des licences joints à chaque publication (CDLA-Permissive-2.0 § 2.1, Apache-2.0 § 4 a) : un fichier
# <identifiant SPDX>.txt par licence de construire.LICENCES_PERMISES. Provenance : DONNEES-LICENCES.md.
DOSSIER_LICENCES = Path(__file__).resolve().parents[1] / "licences"
TEXTE = (
    "Fichiers de lieux par département (format 1) pour l’application Cap Métropole : un SQLite compressé par "
    "département et manifest.json, publié en dernier.\n\n"
    "Données : Overture Maps Foundation (overturemaps.org). Meta, Microsoft, PinMeTo, Uberall, DAC, OpenTravel, "
    "BrightQuery : CDLA-Permissive-2.0. Foursquare : Apache-2.0 (Copyright 2024 Foursquare Labs, Inc. ; données "
    "transformées au schéma Overture). AllThePlaces : CC0-1.0. Licence de chaque lieu : colonne licences, "
    "toujours l’une de ces trois. Textes des licences joints : "
    + ", ".join(f"{licence}.txt" for licence in construire.LICENCES_PERMISES) + ". "
    "Découpage par département : IGN, ADMIN EXPRESS COG (date de lecture des contours dans meta.attribution de "
    "chaque fichier), Licence Ouverte 2.0.\n\n"
    "Détails : README.md et DONNEES-LICENCES.md du dépôt."
)
MOTIF_FICHIER = re.compile(r"^lieux-(?P<dep>[0-9AB]{2,3})-(?P<pub>\d{4}-\d{2}-\d{2}\.\d+)\.sqlite\.gz$")


def cle_publication(publication: str) -> tuple:
    date, _, numero = publication.partition(".")
    return (date, int(numero or 0))


def a_faire(publie: str | None, derniere: str, forcer: bool = False) -> bool:
    """Reconstruire seulement si Overture a publié une version plus récente (ou si on force)."""
    if forcer or not publie:
        return True
    return cle_publication(derniere) > cle_publication(publie)


def assets_a_retirer(noms: list[str], courante: str) -> list[str]:
    """Fichiers de département de plus d’une version de retard sur « courante ».

    On garde la version courante et la plus récente des versions antérieures. Les autres noms
    (manifest.json, fichiers inconnus) ne sont jamais retirés, ni une version plus récente que « courante ».
    """
    versions = {m.group("pub") for m in map(MOTIF_FICHIER.match, noms) if m}
    anterieures = sorted((v for v in versions if cle_publication(v) < cle_publication(courante)), key=cle_publication)
    gardees = {courante} | ({anterieures[-1]} if anterieures else set())
    retirer = []
    for nom in noms:
        m = MOTIF_FICHIER.match(nom)
        if m and m.group("pub") not in gardees and cle_publication(m.group("pub")) < cle_publication(courante):
            retirer.append(nom)
    return sorted(retirer)


def verifier_dossier(dossier: Path) -> dict:
    """Le manifeste du dossier et ses fichiers concordent (taille, SHA-256) ; retourne le manifeste."""
    manif = json.loads((dossier / "manifest.json").read_text(encoding="utf-8"))
    if manif.get("format") != construire.FORMAT:
        raise SystemExit("manifeste : format inattendu")
    for code, entree in manif["departements"].items():
        chemin = dossier / entree["fichier"]
        if not chemin.is_file():
            raise SystemExit(f"fichier absent pour {code}")
        if chemin.stat().st_size != entree["octets"] or construire.sha256_fichier(chemin) != entree["sha256"]:
            raise SystemExit(f"taille ou empreinte fausse pour {code}")
    return manif


def textes_licences(dossier: Path = DOSSIER_LICENCES) -> list[Path]:
    """Textes à joindre, un par licence permise (ordre de LICENCES_PERMISES) ; arrêt si l’un manque ou est vide."""
    chemins = [dossier / f"{licence}.txt" for licence in construire.LICENCES_PERMISES]
    for chemin in chemins:
        if not chemin.is_file() or chemin.stat().st_size == 0:
            raise SystemExit(f"texte de licence absent : {chemin.name}")
    return chemins


def gh(*arguments: str, entree: str | None = None) -> str:
    resultat = subprocess.run(["gh", *arguments], input=entree, capture_output=True, text=True)
    if resultat.returncode != 0:
        raise RuntimeError(f"gh {arguments[0]} {arguments[1] if len(arguments) > 1 else ''} : "
                           + resultat.stderr.strip()[-400:])
    return resultat.stdout


def publication_github(depot: str, etiquette: str) -> dict:
    try:
        return json.loads(gh("api", f"repos/{depot}/releases/tags/{etiquette}"))
    except RuntimeError as erreur:
        if "404" not in str(erreur) and "Not Found" not in str(erreur):
            raise
    corps = json.dumps({"tag_name": etiquette, "target_commitish": "main", "name": TITRE, "body": TEXTE,
                        "draft": False, "prerelease": False, "make_latest": "true"})
    print(f"création de la publication « {etiquette} »", file=sys.stderr)
    return json.loads(gh("api", "-X", "POST", f"repos/{depot}/releases", "--input", "-", entree=corps))


def lister_assets(depot: str, identifiant: int) -> list[dict]:
    sortie = gh("api", "--paginate", f"repos/{depot}/releases/{identifiant}/assets?per_page=100",
                "--jq", ".[] | {id, name, size}")
    return [json.loads(ligne) for ligne in sortie.splitlines() if ligne.strip()]


def publier(dossier: Path, depot: str, etiquette: str, licences: Path = DOSSIER_LICENCES) -> None:
    manif = verifier_dossier(dossier)
    textes = textes_licences(licences)
    publication = publication_github(depot, etiquette)
    if publication.get("body") != TEXTE:
        gh("api", "-X", "PATCH", f"repos/{depot}/releases/{publication['id']}", "--input", "-",
           entree=json.dumps({"body": TEXTE}))
        print("texte de la publication mis à jour", file=sys.stderr)
    # Les textes des licences d’abord : aucun fichier de lieux n’est en ligne sans eux.
    gh("release", "upload", etiquette, *map(str, textes), "--clobber", "-R", depot)
    print(f"textes des licences téléversés : {len(textes)}", file=sys.stderr)
    fichiers = [dossier / e["fichier"] for _, e in sorted(manif["departements"].items(),
                                                          key=lambda kv: construire.cle_departement(kv[0]))]
    for debut in range(0, len(fichiers), 10):
        lot = fichiers[debut:debut + 10]
        gh("release", "upload", etiquette, *map(str, lot), "--clobber", "-R", depot)
        print(f"téléversés : {debut + len(lot)}/{len(fichiers)}", file=sys.stderr)
    # Le manifeste en dernier : un client ne voit jamais un manifeste qui annonce un fichier absent.
    gh("release", "upload", etiquette, str(dossier / "manifest.json"), "--clobber", "-R", depot)
    print("manifest.json téléversé", file=sys.stderr)
    assets = lister_assets(depot, publication["id"])
    noms = {a["name"]: a["id"] for a in assets}
    for nom in assets_a_retirer(list(noms), manif["overture"]):
        gh("api", "-X", "DELETE", f"repos/{depot}/releases/assets/{noms[nom]}")
        print(f"retiré : {nom}", file=sys.stderr)


def manifeste_publie(depot: str, etiquette: str) -> dict | None:
    url = f"https://github.com/{depot}/releases/download/{etiquette}/manifest.json"
    requete = urllib.request.Request(url, headers={"User-Agent": construire.USER_AGENT})
    try:
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            return json.loads(reponse.read())
    except urllib.error.HTTPError as erreur:
        if erreur.code == 404:
            return None
        raise


def etat(depot: str, etiquette: str, forcer: bool, sortie_github: str | None) -> bool:
    derniere = construire.derniere_publication(construire.lire_json(construire.STAC_CATALOGUE))
    publie = manifeste_publie(depot, etiquette)
    version_publiee = publie.get("overture") if publie else None
    faire = a_faire(version_publiee, derniere, forcer)
    print(f"Overture : {derniere} ; publiée : {version_publiee or 'aucune'} ; reconstruire : {'oui' if faire else 'non'}",
          file=sys.stderr)
    if sortie_github:
        with open(sortie_github, "a", encoding="utf-8") as f:
            f.write(f"a_faire={'true' if faire else 'false'}\npublication={derniere}\n")
    return faire


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--depot", default=os.environ.get("GITHUB_REPOSITORY", DEPOT))
    parseur.add_argument("--etiquette", default=ETIQUETTE)
    sous = parseur.add_subparsers(dest="commande", required=True)
    p_etat = sous.add_parser("etat")
    p_etat.add_argument("--forcer", action="store_true")
    p_etat.add_argument("--sortie-github", default=os.environ.get("GITHUB_OUTPUT"))
    p_pub = sous.add_parser("publier")
    p_pub.add_argument("--dossier", required=True)
    args = parseur.parse_args(argv)
    if args.commande == "etat":
        etat(args.depot, args.etiquette, args.forcer, args.sortie_github)
    else:
        publier(Path(args.dossier), args.depot, args.etiquette)
    return 0


if __name__ == "__main__":
    sys.exit(main())
