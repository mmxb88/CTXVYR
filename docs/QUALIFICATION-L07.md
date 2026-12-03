# V0.1-L07 — candidat non exécuté

Parent attendu `517b6a87cf971276c3b8da74fdb93c2d3d4c3b46`, arbre `e0e78cce5539a2e328dc9790d94f6f33d75451b8`. Trois ajouts seulement : `aco/bounded.py`, `tests/test_bounded.py`, ce document. L01–L06 intacts. Aucun changement de schéma SQLite ni raccord automatique.

## Contrat et limites

API opt-in `diagnose_bounded(Journal, ...)` : même enveloppe L06, mêmes limites L06, six limites supplémentaires obligatoires sans valeur par défaut. Entiers stricts positifs <= 2^63-1. `LimitExceeded` (sous-classe de `Conflict`) refuse le rapport entier. Aucune autorisation d'action.

- `page_size`: maximum de métadonnées par page SQL (pagination par clé primaire, pas OFFSET). Au plus un élément sentinelle au-delà du budget de lignes; aucun décodage de la sentinelle. `max_rows`: nombre de lignes d'événements décodées au maximum.
- `max_row_bytes`: limite par événement (somme des tailles SQLite en octets de id, business_key, body, sha256) et sur l'id du checkpoint; `max_total_bytes`: cumul de ces mêmes tailles, checkpoint inclus. Contrôle avant récupération Python du corps. Ne compte pas les entiers, le projet déjà fourni, l'enveloppe Python, les buffers SQLite ni les accès disque. Le calcul SQL des longueurs peut lui-même lire des pages du corps; ce n'est pas une limite d'I/O physique.
- `max_replay_visits`: cumul des événements introduits dans le rejeu et des activations depuis la file future, courant et préfixes historiques inclus. Rejeu incrémental dans l'ordre des séquences lorsque le temps avance; réinitialisation et rejeu compté si les heures de reçus de tâches différentes reculent. Le choix du dernier événement visible se fait par position, pas par ordre de sortie de la file future.
- `max_projection_entries`: cumul du nombre de clés visibles transmises aux projections compactes, avant chaque projection. Les révisions expirées les plus récentes restent présentes pour éviter une résurrection. L03 et les fonctions auxiliaires L06 sont réutilisées; le corps de diagnostic L06 est adapté dans un nouveau module. Parité attendue du dictionnaire complet sur états admis, et refus des incohérences, pas nécessairement même premier motif d'erreur en cas d'erreurs multiples.

Une transaction de lecture sur la connexion L01 fixe le dernier checkpoint et les pages; la projection utilise ensuite uniquement la copie en mémoire. Les mêmes contrôles `_decode` sont utilisés. Le contrat présume une base L01 valide et append-only, des horodatages canoniques et l'usage exclusif de la connexion par le propriétaire. Il ne prouve ni authenticité des reçus ni intégrité contre un attaquant pouvant réécrire contenu et empreinte. Une base dépassant les plafonds est refusée, pas résumée. Pas encore de reprise inter-appels, de stockage paginé du résultat, ni de cache persistant. L03 peut encore parcourir des graphes de dépendances/proofs et `_cycle` effectuer des comparaisons répétées; les compteurs ne sont pas un plafond CPU, RSS, disque, temps ou tokens. Aucun gain revendiqué sans mesures.

## Admission préalable

Vérifier SHA-256 original du patch, parent et arbre exacts, trois ajouts uniquement; commit candidat distinct dans copie locale isolée sans remote. Consigner SHA et arbre. Admission exacte du SHA et de ce protocole sous garde Debian WSL2 existante, cinq verrous, file exclusive, hors réseau et plafonds CPU/RAM/temps/disque approuvés inchangés. Sinon BLOCKED, aucune exécution. Aucun push, Actions, fusion, publication, action réelle, calcul distant ou frais.

## Après admission seulement

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_bounded
```

Vérifier SHA/arbre et propreté avant et après. Une passe seulement, 14 méthodes ciblées attendues, exit 0 non acquis. Aucun discover, aucune relance des suites L01–L06. Import des fixtures et appel du moteur L06 comme oracle sur les **nouvelles** données synthétiques L07 uniquement. Consigner journal SHA-256, versions, code, commandes, durée, CPU, RSS, pic cgroup, swap/OOM, état Git, limites et toute divergence. Arrêter et transmettre le premier échec sans modifier le candidat. Pas de benchmark, pas de mesure de qualité LLM. Aucun résultat partiel publié.
