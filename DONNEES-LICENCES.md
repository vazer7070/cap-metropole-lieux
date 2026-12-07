# Licences des données

Le dépôt contient deux choses aux licences distinctes :

- **les outils** (`outils/`, l’action GitHub) : licence MIT, voir [LICENSE](LICENSE) ;
- **les fichiers de lieux** publiés dans la publication « lieux » (`lieux-<dép>-<publication>.sqlite.gz`,
  `manifest.json`) : ce sont des extraits du thème « places » d’[Overture Maps](https://overturemaps.org). Chaque lieu
  garde la licence de la ou des sources dont il provient. La licence MIT ne s’applique pas à ces données.

## Licence de chaque lieu

Overture assemble des lieux venus de plusieurs fournisseurs ; chaque enregistrement indique ses sources
(`sources[].dataset`) et la licence de chacune (`sources[].license`). Les fichiers de lieux reprennent ces deux
informations dans les colonnes `sources` et `licences` de la table `lieu` : valeurs uniques, triées, séparées par une
virgule (par exemple `sources = "Foursquare,meta"` et `licences = "Apache-2.0,CDLA-Permissive-2.0"`). Un lieu né de
plusieurs sources est soumis à chacune de leurs licences.

| Source (colonne `sources`) | Licence (colonne `licences`) | Lieux gardés (2026-11-18.0) |
| --- | --- | ---: |
| meta | CDLA-Permissive-2.0 | 1 146 272 |
| BrightQuery (jamais seule, voir README) | CDLA-Permissive-2.0 | 297 539 |
| Foursquare | Apache-2.0 | 154 937 |
| AllThePlaces | CC0-1.0 | 120 854 |
| Uberall | CDLA-Permissive-2.0 | 82 145 |
| PinMeTo | CDLA-Permissive-2.0 | 18 840 |
| DAC | CDLA-Permissive-2.0 | 1 487 |
| Microsoft | CDLA-Permissive-2.0 | 248 |
| OpenTravel | CDLA-Permissive-2.0 | 77 |

Comptes avant fusion des doublons, sur tout le périmètre ; un lieu peut avoir plusieurs sources. Aucune source du thème
« places » ne vient d’OpenStreetMap : rien dans ces fichiers n’est sous ODbL.

Overture ajoute à chaque lieu une entrée technique `Overture` (sous CDLA-Permissive-2.0 : consolidation, score de
confiance). Elle ne décrit pas l’origine du lieu ; elle n’est pas reprise dans les colonnes `sources` et `licences`,
mais la contribution d’Overture reste sous CDLA-Permissive-2.0, ce que dit l’attribution.

### Liste blanche

Seules trois licences entrent dans les fichiers : **CDLA-Permissive-2.0, Apache-2.0, CC0-1.0** (identifiants SPDX,
comparés à l’identique ; `LICENCES_PERMISES` dans `outils/construire.py`). À la construction, un lieu dont une
source, entrée technique `Overture` comprise, porte une autre licence ou n’en porte aucune est écarté (motif
`licence_non_permise`) et compté dans le bilan, avec le nom des licences trouvées. La colonne `licences` d’un
fichier publié ne contient donc que ces trois valeurs. L’application Cap Métropole vérifie la même liste et refuse
un fichier qui en sortirait ; les deux listes sont tenues identiques.

### Textes des licences

CDLA-Permissive-2.0 (§ 2.1) et Apache-2.0 (§ 4 a) demandent de remettre le texte de la licence avec les données
partagées. Les trois textes sont donc dans le dossier [`licences/`](licences/) et `outils/publier.py` les joint à
chaque publication « lieux », avant les fichiers des départements : pièces `CDLA-Permissive-2.0.txt`,
`Apache-2.0.txt` et `CC0-1.0.txt` (jamais retirées). La publication s’arrête si l’un d’eux manque.

Provenance (aucun texte écrit de mémoire ; ajoutés le 2026-12-07, sans requête vers les sites des licences) :

| Fichier | Source | SHA-256 |
| --- | --- | --- |
| `CDLA-Permissive-2.0.txt` | paquet PyPI `licensedcode-data` 33.0.0 (base LicenseDB de ScanCode, AboutCode), fichier `licensedcode/data/licenses/cdla-permissive-2.0.LICENSE`, lu sans être installé ; en-tête YAML de ScanCode retiré, texte inchangé. Identique mot pour mot à la copie de la page SPDX (spdx.org/licenses/CDLA-Permissive-2.0.html) contenue dans le paquet PyPI `spdx-licenses` 0.1.13. | `4531a67d443284d93ffed0803df5b10634aff21c3d77e381f2d48af01d875868` |
| `Apache-2.0.txt` | copie à l’octet de `/usr/share/common-licenses/Apache-2.0` (paquet Ubuntu `base-files` 13ubuntu10.5). Identique mot pour mot aux copies de `licensedcode-data` 33.0.0 et `spdx` 2.5.1 (PyPI). | `cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30` |
| `CC0-1.0.txt` | copie à l’octet de `/usr/share/common-licenses/CC0-1.0` (`base-files` 13ubuntu10.5). Identique mot pour mot à la copie de `licensedcode-data` 33.0.0. | `a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499` |

« Mot pour mot » : mêmes mots dans le même ordre, blancs et retours à la ligne mis à part. Le texte
CDLA-Permissive-2.0 n’a pas été comparé au fichier publié par ses auteurs (dépôt Community-Data-License-Agreements),
inaccessible ici : sa mise en page (retours à la ligne) peut en différer. `outils/tests/test_publication.py` vérifie
les empreintes : un texte de licence ne se retouche pas.

Références en ligne :

- CDLA-Permissive-2.0 : <https://cdla.dev/permissive-2-0/>
- Apache-2.0 : <https://www.apache.org/licenses/LICENSE-2.0>
- CC0-1.0 : <https://creativecommons.org/publicdomain/zero/1.0/>

### Foursquare

Avis exigé (Apache-2.0, section 4) : « Data from Foursquare. Copyright 2024 Foursquare Labs, Inc. All rights reserved.
Available under Apache 2.0. Foursquare data was transformed to the Overture schema. » Le fichier NOTICE de Foursquare
est référencé par la page d’attribution d’Overture : <https://docs.overturemaps.org/attribution/> ; il n’est pas
joint à la publication (aucune copie sûre de ce fichier n’était disponible hors réseau), mais l’avis ci-dessus figure
dans le texte de la publication « lieux » et dans `meta.attribution` de chaque fichier. Les données
Foursquare sont modifiées ici (filtrées, normalisées, fusionnées, converties en SQLite) ; le présent dépôt le déclare.

## Découpage par département

Le rattachement des lieux aux départements utilise les contours officiels de l’IGN (ADMIN EXPRESS COG, couche
`ADMINEXPRESS-COG.LATEST:departement`, service WFS de la Géoplateforme), sous
[Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/). Aucune géométrie de l’IGN n’est
publiée : seul le code du département choisit le fichier où va chaque lieu. Mention : « IGN, ADMIN EXPRESS COG
(contours lus le AAAA-MM-JJ) », où AAAA-MM-JJ est la date (UTC) de lecture du service par la construction. L’édition
(millésime) de la couche n’est pas lue : la date de dernière mise à jour des contours, que demande la Licence Ouverte
2.0, n’est pas connue de l’outil ; la date de lecture est donnée à la place (limite connue).

## Attribution à afficher

Chaque fichier porte le texte d’attribution dans `meta.attribution`. Une application ou une publication qui utilise
ces données doit au minimum mentionner :

> Lieux : Overture Maps Foundation (overturemaps.org), sources et licences par lieu : CDLA-Permissive-2.0, Apache-2.0
> (Foursquare : Copyright 2024 Foursquare Labs, Inc., données transformées au schéma Overture) ou CC0-1.0.
> Découpage par département : IGN, ADMIN EXPRESS COG (contours lus le AAAA-MM-JJ), Licence Ouverte 2.0.

Référence : <https://docs.overturemaps.org/attribution/> (citation « Overture Maps Foundation, overturemaps.org » et
attributions propres à chaque source).
