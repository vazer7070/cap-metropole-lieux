# cap-metropole-lieux

Fichiers de lieux (commerces, services, équipements publics…) **par département**, pour l’application Android
Cap Métropole. L’application télécharge le fichier entier de son département, puis cherche sur le téléphone : aucune
position, aucun texte cherché n’est envoyé. Les lieux viennent d’[Overture Maps](https://overturemaps.org) (pas de
Google, pas d’OpenStreetMap).

Ce dépôt contient l’outil d’extraction (`outils/`), ses tests et l’action GitHub mensuelle. Les fichiers eux-mêmes sont
des pièces de la publication à étiquette fixe **`lieux`** :

- <https://github.com/vazer7070/cap-metropole-lieux/releases/download/lieux/manifest.json>
- `https://github.com/vazer7070/cap-metropole-lieux/releases/download/lieux/<fichier>` (nom donné par le manifeste)
- `…/releases/download/lieux/CDLA-Permissive-2.0.txt`, `Apache-2.0.txt`, `CC0-1.0.txt` : textes des licences des
  données, joints à la publication (copies du dossier [`licences/`](licences/))

Ces adresses répondent par une redirection (302) vers l’hôte de stockage de GitHub
**`release-assets.githubusercontent.com`** : une application qui restreint ses destinations doit déclarer
`github.com` et cet hôte. GitHub voit l’adresse IP de qui télécharge, comme pour tout téléchargement.

## Sources et licences

| Source | Rôle | Licence |
| --- | --- | --- |
| Overture Maps Foundation, thème `places` (meta, Microsoft, PinMeTo, Uberall, DAC, OpenTravel, BrightQuery) | les lieux | CDLA-Permissive-2.0 |
| Overture, thème `places`, source Foursquare | les lieux | Apache-2.0 |
| Overture, thème `places`, source AllThePlaces | les lieux | CC0-1.0 |
| IGN, ADMIN EXPRESS COG (WFS de la Géoplateforme) | contours des départements, pour le rattachement seulement (rien n’est publié) | Licence Ouverte 2.0 |
| Catalogue STAC d’Overture | dernière publication, emprise des fichiers | (métadonnées) |

La licence de chaque lieu est dans les colonnes `sources` et `licences` du fichier, toujours l’une des trois licences
permises (voir « Licences permises ») ; détail et comptes dans [DONNEES-LICENCES.md](DONNEES-LICENCES.md). Les textes
de ces licences sont dans [`licences/`](licences/) et joints à chaque publication « lieux » (CDLA-Permissive-2.0
§ 2.1 et Apache-2.0 § 4 a demandent de remettre le texte avec les données) ; leur provenance est dans
DONNEES-LICENCES.md. Les outils sont sous licence MIT ([LICENSE](LICENSE)), qui ne couvre pas les données.

## Attribution

Overture demande de citer « Overture Maps Foundation, overturemaps.org » et l’attribution propre à chaque source
(<https://docs.overturemaps.org/attribution/>). Pour les lieux : CDLA-Permissive-2.0 (meta, Microsoft…), Apache-2.0
avec l’avis de Foursquare (« Data from Foursquare. Copyright 2024 Foursquare Labs, Inc. All rights reserved. Available
under Apache 2.0. Foursquare data was transformed to the Overture schema. »), CC0-1.0 (AllThePlaces). Chaque fichier
porte le texte à afficher dans `meta.attribution` :

> Lieux : Overture Maps Foundation (overturemaps.org), publication 2026-11-18.0 ; sources et licences par lieu
> (colonnes sources et licences) : CDLA-Permissive-2.0, Apache-2.0 (Foursquare : Copyright 2024 Foursquare Labs, Inc.,
> données transformées au schéma Overture) ou CC0-1.0. Découpage par département : IGN, ADMIN EXPRESS COG (contours
> lus le AAAA-MM-JJ), Licence Ouverte 2.0.

`AAAA-MM-JJ` est la date (UTC) à laquelle la construction a lu les contours de l’IGN, aussi notée dans le bilan
(`contours_ign`). L’outil lit la couche la plus récente du service (`ADMINEXPRESS-COG.LATEST`) sans lire son édition
(millésime) : il connaît la date de lecture, pas celle de la dernière mise à jour des contours que demande la Licence
Ouverte 2.0 (limite connue). Les fichiers publiés le 2026-12-07 portent encore le texte sans date ; la construction
suivante l’ajoute.

## Format 1

Contrat commun à ce dépôt et à l’application (décision D-R15). Toute évolution incompatible change le numéro de format.

### Manifeste

```json
{"format": 1, "overture": "2026-11-18.0", "genere": "2026-12-07T08:00:00Z",
 "departements": {"13": {"fichier": "lieux-13-2026-11-18.0.sqlite.gz", "octets": 4437442,
                         "sha256": "…64 caractères hexadécimaux…", "lieux": 46488}, "…": {}}}
```

- `departements` : un objet par code INSEE (« 01 » … « 95 », « 2A », « 2B », « 971 » … « 976 »), dans l’ordre INSEE ;
  `octets` et `sha256` portent sur le fichier **compressé** tel que téléchargé ; `lieux` = lignes de la table `lieu`.
- Fichier : `lieux-<dép>-<publication Overture>.sqlite.gz`.
- Le manifeste est publié **en dernier** : il n’annonce que des fichiers déjà en ligne. Les fichiers de la version
  précédente restent en ligne jusqu’à la publication suivante (un mois environ) ; les plus anciens sont retirés.

### Fichier d’un département

SQLite 3 compressé par gzip (niveau 9, en-tête sans nom ni date : mêmes données, mêmes octets). Base sans extension,
lisible par `android.database.sqlite` ; journal en mode DELETE (pas de WAL), pages de 4096 octets, après `VACUUM`.

```sql
CREATE TABLE meta(cle TEXT PRIMARY KEY, valeur TEXT);
-- cle : format ("1"), overture (publication), departement (code INSEE), genere (date ISO UTC), attribution
CREATE TABLE lieu(id INTEGER PRIMARY KEY, nom TEXT NOT NULL, nom_norm TEXT NOT NULL, categorie TEXT NOT NULL,
                  base TEXT, lat REAL NOT NULL, lon REAL NOT NULL, adresse TEXT, commune TEXT, cp TEXT,
                  marque TEXT, confiance REAL, sources TEXT, licences TEXT);
CREATE INDEX idx_lieu_lat ON lieu(lat);
CREATE INDEX idx_lieu_categorie_lat ON lieu(categorie, lat);
CREATE INDEX idx_lieu_nom_norm ON lieu(nom_norm);
```

| Colonne | Contenu |
| --- | --- |
| `id` | 1 … n, lignes triées par latitude (puis longitude) ; pas stable d’une publication à l’autre |
| `nom` | `names.primary` d’Overture, blancs réduits |
| `nom_norm` | nom normalisé (définition ci-dessous) |
| `categorie` | `taxonomy.primary` (ex. `bakery`, `pharmacy`, `train_station`, `city_hall`) |
| `base` | `basic_category` (catégorie plus large, ex. `food_or_beverage_store`), peut être NULL |
| `lat`, `lon` | WGS 84, 6 décimales |
| `adresse`, `commune`, `cp` | première adresse d’Overture (`freeform`, `locality`, `postcode`) ; `cp` à 5 chiffres ou NULL |
| `marque` | `brand.names.primary` (enseigne), peut être NULL |
| `confiance` | `confidence` d’Overture, 3 décimales, toujours ≥ 0,40 |
| `sources`, `licences` | jeux de données et licences, uniques, triés, séparés par une virgule |

`nom_norm` (à reproduire à l’identique sur le texte cherché) : 1. `œ`→`oe`, `æ`→`ae`, `ß`→`ss` ; 2. décomposition
Unicode NFD et retrait des marques (catégories Mn, Mc, Me) ; 3. minuscules ; 4. tout caractère qui n’est ni une lettre
(L*) ni un chiffre décimal (Nd) devient une espace ; 5. espaces multiples réduites à une, sans espace au début ni à la
fin. Exemple : « L’Œuf  à la Coque ! » → `l oeuf a la coque`.

Sur Android : décompresser dans le stockage de l’application, vérifier le SHA-256 du `.gz`, puis ouvrir avec
`SQLiteDatabase.openDatabase(chemin, null, OPEN_READONLY | NO_LOCALIZED_COLLATORS)` (la base n’a pas de table
`android_metadata`).

## Méthode (`outils/construire.py`)

1. **Publication** : champ `latest` du catalogue <https://stac.overturemaps.org/catalog.json>.
2. **Fichiers lus** : items STAC de `places/place` dont l’emprise touche celle des départements demandés ; lecture
   HTTPS des GeoParquet (`overturemaps-us-west-2.s3.us-west-2.amazonaws.com`) par DuckDB 2.0.1 (épinglé), avec filtre
   sur `bbox` : seuls les groupes de lignes utiles sont téléchargés.
3. **Rattachement** (voir plus bas), puis **filtres**, **normalisation**, **fusion des doublons**.
4. **Écriture** : un SQLite par département (module `sqlite3`), index, `VACUUM`, gzip, SHA-256, puis `manifest.json`.

Le journal ne contient que des comptes, des tailles et des durées (aucun nom de lieu, aucune position).

### Filtres

Dans cet ordre (le premier qui s’applique donne le motif compté) ; comptes de la construction complète, 2026-11-18.0,
sur les lieux rattachés au périmètre :

| Motif | Règle | Lieux écartés |
| --- | --- | ---: |
| `ferme` | `operating_status` = `permanently_closed` ou `temporarily_closed` | 215 928 |
| `sans_source` | aucune source hormis l’entrée technique `Overture` | 0 |
| `brightquery_seul` | seule source BrightQuery (registre d’entreprises : sièges, auto-entrepreneurs au domicile, noms de personnes) | 1 883 636 |
| `sans_nom` | nom vide (ou vide une fois normalisé) | 1 |
| `sans_categorie` | `taxonomy.primary` vide | 38 707 |
| `categorie_exclue` | catégorie exclue (liste ci-dessous) | 209 531 |
| `licence_non_permise` | une source, entrée technique `Overture` comprise, a une licence hors liste blanche (ci-dessous) ou n’en a pas | — (motif ajouté après cette construction ; 0 lieu publié hors liste) |
| `confiance` | `confidence` absente ou < 0,40 | 149 896 |

Gardés : 1 469 696, dont 5 705 fusionnés (même `nom_norm` à moins de 30 m) : **1 463 991 lieux publiés**.

Chaque construction écrit ces comptes dans le bilan (`--bilan`) : par département (`departements`, chaque motif
présent, à 0 s’il ne s’applique pas) et pour tout le périmètre (`ecartes`).

### Licences permises (liste blanche)

Un fichier ne contient que des lieux dont **toutes** les sources sont sous l’une de ces licences (identifiants SPDX
de `sources[].license`, comparés à l’identique) : `CDLA-Permissive-2.0`, `Apache-2.0`, `CC0-1.0`
(`LICENCES_PERMISES` dans `outils/construire.py`). Un lieu dont une source porte une autre licence, ou aucune, est
écarté et compté sous `licence_non_permise` ; le bilan nomme les licences trouvées (`licences_non_permises`), le
journal et le résumé de l’action le signalent, et la publication mensuelle continue sans ces lieux.

L’application vérifie la même liste (`PlacesPack`) et refuse un fichier qui contiendrait une autre licence (l’ancien
fichier est gardé). Les deux listes doivent rester identiques : pour accepter une nouvelle licence, l’ajouter aux
deux endroits, joindre son texte (dossier [`licences/`](licences/)) et compléter l’attribution.

Mesure (2026-11-18.0) : les 101 fichiers publiés n’ont que ces trois licences (lieux portant CDLA-Permissive-2.0 :
1 194 530 ; Apache-2.0 : 154 936 ; CC0-1.0 : 120 785 ; un lieu peut en porter plusieurs) ; dans l’extrait `sud.parquet` (Bouches-du-Rhône et Vaucluse, 227 115 lieux
avant tout filtre, entrée technique `Overture` comprise), aucun lieu n’a une autre licence.

### Confiance minimale : 0,40

Mesure (`sud.parquet`, extrait d’Overture 2026-11-18.0) : tous les lieux à moins de 500 m de trois points publics
(centre d’Avignon, gare de Miramas, centre de Marseille), après les autres filtres, comparés aux objets nommés
d’OpenStreetMap (Overpass) du même cercle : un lieu est « confirmé » si un objet OSM de nom semblable est à moins de
100 m.

| Confiance | Lieux | Confirmés par OSM |
| --- | ---: | ---: |
| < 0,2 | 52 | 6 % |
| 0,2 – 0,3 | 104 | 9 % |
| 0,3 – 0,4 | 106 | 9 % |
| 0,4 – 0,5 | 130 | 18 % |
| 0,5 – 0,6 | 223 | 7 % |
| 0,6 – 0,7 | 211 | 15 % |
| 0,7 – 0,8 | 586 | 16 % |
| 0,8 – 0,9 | 371 | 20 % |
| ≥ 0,9 | 1 274 | 53 % |

Part des 2 173 objets OSM retrouvés selon le seuil : 45 % sans seuil, 43 % à 0,4, 42 % à 0,5 et 0,6, 37 % à 0,8.

Pourquoi 0,40 : les trois tranches sous 0,4 sont les moins confirmées (6 à 9 %), presque toutes d’une seule source
(meta) ; les retirer écarte 262 des 3 057 lieux mesurés (9 %) en ne perdant que 25 des 2 173 objets OSM retrouvés
(1 point). Monter à 0,5 ou 0,6 retirerait 130 ou 353 lieux de plus pour perdre 20 puis 34 objets OSM retrouvés, sans
gain net de qualité (la tranche 0,4 – 0,5 est mieux confirmée que 0,5 – 0,6). OSM n’étant pas complet, « non confirmé » ne veut pas dire « faux » : le taux
mesure la tendance, pas l’exactitude. Le seuil se change par `--seuil` (essais seulement).

### Catégories exclues

Un lieu est exclu si sa catégorie ou un nœud de `taxonomy.hierarchy` est dans la liste, **sauf** si l’un d’eux est
gardé (`sewing_and_alterations`, `tailor`, `key_and_locksmith`, `recycling_center` : boutiques où l’on se rend).
Règle : on écarte ce qui n’accueille pas de public sur place. Liste exacte : `CATEGORIES_EXCLUES` dans
`outils/construire.py`.

- Services chez le client (artisans, ménage, jardin…), dont le siège est souvent un domicile : `home_service`,
  `building_or_construction_service`.
- Entreprises sans accueil du public : `b2b_service`, `corporate_or_business_office`, `industrial_facility_or_service`,
  `environmental_or_ecological_service`, `software_development`, `computer_hardware_company`, `machine_shop`,
  `elevator_service`, `commercial_refrigeration`, `janitorial_service`, `cleaning_service`, `advertising_agency`,
  `marketing_agency`, `internet_marketing_service`, `social_media_agency`, `public_relations`, `writing_service`,
  `business_consulting`, `broadcasting_media_production`, `media_news_company`, `media_agency`, `publisher`,
  `print_media`, `music_production`, `record_label`, `movie_television_studio`, `theatrical_production`,
  `radio_station`, `media_service`.
- Services à domicile, en ligne ou itinérants, souvent au nom d’une personne : `design_service`,
  `event_or_party_service`, `event_photography_service`, `spiritual_advising`, `life_coach`, `fitness_trainer`,
  `dog_trainer`, `nanny_service`, `personal_assistant`, `house_sitting`, `food_delivery_service`,
  `taxi_or_ride_share_service`.
- Organisations sans lieu à visiter : `sport_league`, `sport_team`, `political_organization`,
  `political_party_office`.
- Logements de particuliers : `private_lodging`.

### Fusion des doublons

Même `nom_norm` à moins de 30 m : le lieu de plus haute confiance (puis le plus complet) est gardé ; il reçoit l’union
des sources et licences et les champs vides (`base`, `adresse`, `commune`, `cp`, `marque`) de l’autre. Pas de chaîne :
un lieu n’absorbe que ceux qui sont à moins de 30 m de lui.

### Rattachement au département

- Contours **officiels de l’IGN** (ADMIN EXPRESS COG, WFS `data.geopf.fr`, GeoJSON en WGS 84), découpés en morceaux sur
  une grille de 0,1° pour que la jointure spatiale de DuckDB (`ST_Intersects`) reste rapide.
- Un lieu appartient au département dont le contour le contient ; sur une limite commune (ou un léger recouvrement des
  contours), le plus petit code gagne : un lieu n’est jamais dans deux fichiers.
- Repli près de la côte : un lieu gardé hors de tout contour (quai, plage, ponton) est rattaché au département le plus
  proche s’il est à moins de 1 000 m **et** que son code postal désigne ce même département (évite Monaco, la Suisse,
  l’Espagne…). 1 858 lieux ainsi en 2026-11-18.0, contre 3 965 537 par polygone.
- Construction partielle (`--departements`) : les départements voisins sont chargés pour le rattachement sans être
  écrits ; un lieu situé chez un voisin lui revient, et les fichiers sont identiques à ceux de la construction complète.
- Pourquoi pas les « divisions » d’Overture : leur subdivision de rang département n’est pas homogène (« county » en
  métropole, avec la Métropole de Lyon à part ; « dependency » outre-mer, aux contours terrestres grossiers) et ce thème
  vient d’OpenStreetMap (ODbL). Les contours de l’IGN font foi et sont sous Licence Ouverte 2.0.

### Périmètre

Les 101 départements que l’application connaît : 01 à 95 (dont 2A et 2B, sans 20), 971 Guadeloupe, 972 Martinique,
973 Guyane, 974 La Réunion, 976 Mayotte.

## Reconstruire

Python 3.12 et DuckDB 2.0.1 (bibliothèque standard pour le reste). Les requêtes faites à la main (STAC, IGN, manifeste
publié) envoient l’agent `CapMetropole-tools/1.0`.

```sh
python3.12 -m venv .venv && .venv/bin/pip install -r outils/requirements.txt
.venv/bin/python -m unittest discover -s outils/tests            # 86 tests, sans réseau
.venv/bin/python outils/construire.py --departements 13,84 --sortie build   # essai court (≈ 30 s)
.venv/bin/python outils/construire.py --sortie build --bilan bilan.json     # tout le périmètre
GH_TOKEN=… .venv/bin/python outils/publier.py publier --dossier build        # publication « lieux »
```

Options : `--publication 2026-11-18.0` (version fixée), `--travail DOSSIER --garder-travail` (base DuckDB de travail),
`--threads`, `--memoire`. `publier.py etat [--forcer]` dit s’il faut reconstruire (dernière version d’Overture déjà
publiée ou non).

## Calendrier

Overture publie une fois par mois, un mercredi (3e ou 4e du mois). L’action `.github/workflows/mise-a-jour.yml` tourne
chaque **jeudi à 05:17 UTC** et à la demande (`workflow_dispatch`, case « forcer ») : tests, puis, seulement si la
dernière version d’Overture n’est pas déjà publiée, construction de tout le périmètre et publication. Elle reconstruit
donc une fois par mois, le lendemain de la publication d’Overture ; les autres jeudis, elle ne republie rien. Ordre de
publication : texte de la publication remis à jour s’il a changé, textes des licences (`licences/`), fichiers des
départements, puis `manifest.json` en dernier, puis retrait des fichiers de plus d’une version de retard (les textes
des licences ne sont jamais retirés).
Une republication forcée de la même version remplace des fichiers de même nom : pendant les quelques minutes du
téléversement, un fichier peut ne plus correspondre au SHA-256 du manifeste encore en ligne. L’application vérifie
l’empreinte et réessaie plus tard ; une nouvelle version d’Overture, elle, a des noms de fichiers nouveaux.

Attention : GitHub désactive les actions planifiées d’un dépôt public sans activité (commit, ticket…) depuis 60 jours,
et la publication de fichiers ne compte pas comme activité. GitHub prévient alors le propriétaire ; il suffit de
réactiver l’action dans l’onglet Actions (bouton « Enable workflow »), ou de la lancer à la main.

## Première construction (2026-12-07, Overture 2026-11-18.0)

Construction complète sur une machine de 4 cœurs (`--threads 4 --memoire 6GB`) :

| Mesure | Valeur |
| --- | --- |
| Durée totale | 223 s (lecture d’Overture 22 s, découpage des contours 71 s, écriture des 101 fichiers 80 s) |
| Octets reçus | Overture 1 235 Mo (7 fichiers « place » sur 16, groupes de lignes utiles seulement) ; IGN 118 Mo ; STAC 0,06 Mo |
| Lieux lus dans les emprises | 8 872 712 ; rattachés au périmètre : 3 967 395 (3 965 537 par polygone, 1 858 par le repli côtier) |
| Lieux publiés | **1 463 991** dans 101 fichiers |
| Taille par département (gzip) | min 118 571 octets (976, 1 235 lieux) ; médiane 1 142 682 (40, 11 963 lieux) ; max 6 931 743 (75, 78 310 lieux) |
| Total | 138 845 622 octets compressés (381 Mo de SQLite décompressés) |
| Disque de travail | ≈ 830 Mo (base DuckDB et contours), supprimable |

Contrôle (lecture des fichiers produits avec `gzip` et `sqlite3` seulement) : retrouvés à leur place, avec la bonne
catégorie, la gare de Miramas (13, à 22 m du point attendu), la gare d’Avignon Centre (84, 24 m), l’hôtel de ville de
Marseille (13, 106 m), la gare de Strasbourg (67, 50 m), la gare de Paris-Gare-de-Lyon (75, 110 m), la gare de
Lille-Flandres (59, 76 m), l’hôtel de ville de Bordeaux (33, 13 m) et celui de Saint-Denis (974, 22 m). Non retrouvés
sous leur nom : l’hôtel de ville de Lyon et le Capitole de Toulouse en tant que mairie (seules la place et les stations
voisines y figurent) : lacunes d’Overture à cette date.

Première publication : faite par l’action, lancée à la demande le 2026-12-07 sur `ubuntu-latest` (tests, puis
construction complète en 273 s, mêmes comptes qu’ici, puis téléversement en 26 s, `manifest.json` en dernier). Les 101
fichiers et le manifeste ont été retéléchargés sans authentification depuis les adresses ci-dessus (une redirection 302
de `github.com` vers `release-assets.githubusercontent.com`) : tailles et SHA-256 conformes au manifeste.

Ajouts postérieurs à cette publication (liste blanche des licences, textes des licences joints, date de lecture des
contours de l’IGN dans `meta.attribution`) : ils prennent effet à la publication suivante, celle d’une nouvelle
version d’Overture ou une republication forcée. Jusque-là, la publication « lieux » n’a pas les pièces
`CDLA-Permissive-2.0.txt`, `Apache-2.0.txt`, `CC0-1.0.txt`, et ses fichiers portent l’attribution sans date.
