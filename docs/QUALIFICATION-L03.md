# V0.1-L03 — candidat non exécuté

Parent attendu `640a63926aef349be2aee76d388f2658e567495a`, arbre `a8fc087ef62963b706ce1bb165c43fb6593d4971`. L01/L02 inchangés. Trois nouveaux chemins : `aco/progress.py`, `tests/test_progress.py`, ce document. Aucune dépendance, migration, écriture distante ou action externe.

## Contrat

Projection en lecture seule de l'unique snapshot `Journal.recover(as_of=...)`. Namespace réservé `task:` dans les clés métier, type `decision`. Valeur exacte : `objective` (ID de révision objectif), `critical_ids` (liste triée unique de toutes les révisions critiques courantes), `status` (`pending`, `in_progress`, `blocked`, `complete`), `depends_on` (clés de tâches triées uniques), `pins` (clé de dépendance vers ID exact de révision, seulement pour `complete`). Une completion exige au moins une référence de preuve; le journal assure l'intégrité et la provenance de ces données, pas leur vérité. Les pins ne remplacent pas les preuves. Les dépendances sont internes au projet. La projection distingue déclaré/effectif, ne modifie aucune entrée et ne publie aucune permission. `ready_for_review` signifie seulement qu'une tâche pending ne présente pas de blocage détecté dans ce périmètre. Une révision critique nouvelle/expirée ou une preuve indisponible provoque un refus ou un réexamen; les révisions futures ne sont pas actives. Une dépendance absente ou incomplète bloque, une completion obsolète est à réexaminer. Un cycle ou un enregistrement réservé mal formé rejette toute la projection. Ordre stable, aucun fallback vers une tâche expirée.

## Admission préalable

Vérifier l'empreinte du patch, parent et arbre exacts, trois ajouts, copie locale sans remote. Préparer un commit local distinct, consigner SHA/arbre. Admission explicite de ce SHA/protocole sous la garde WSL2 existante, cinq verrous, file exclusive, réseau isolé et plafonds CPU/RAM/temps/disque existants. Si non admis, BLOCKED et zéro test. Ne pas élargir la garde. Aucun push, Actions, fusion ou calcul distant.

## Après admission seulement

Dans la copie propre du SHA admis, sous la garde locale :

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_progress
```

Contrôler avant exécution SHA/arbre/propreté; plafond temporel existant via relais. Attendu non acquis : douze méthodes ciblées, exit 0. Une passe; pas de discover ni réexécution L01/L02 (import des fixtures L01 uniquement). Consigner commandes, environnement, journaux et SHA-256, CPU, RSS, pic cgroup, swap/OOM, état Git final. Fixtures synthétiques seulement, preuves locales.

## Limites

Ce lot ne valide pas la véracité sémantique des preuves, la légitimité des objectifs/contraintes stockés, les transitions historiques de statut ou les permissions. Il ne réécrit pas les tâches, ne lance rien, ne détecte pas encore la stagnation, ne calcule pas de pourcentage de progrès. L02 reste indépendant : ses entrées `decision` sont facultatives et la projection L03 n'est pas encore intégrée à son budget. Le snapshot peut être dépassé après lecture; aucune action ne doit se fonder sur la projection seule. La reconstruction charge toujours l'historique entier et la fermeture de preuves peut être répétée; aucun coût de calcul ni mémoire borné à grande échelle. Aucune preuve de performance LLM, de résistance aux coupures électriques, ou de qualification intégrale V0.1.
