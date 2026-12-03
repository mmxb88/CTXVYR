# V0.1-L06 — candidat non exécuté

Parent attendu `27750f4d0ca9c2d6e41fa4134349e32c49400dbe`, arbre `806f24bc6a16c72bb448b030f93ed44ec170ea1f`. Trois ajouts uniquement : `aco/anti_loop.py`, `tests/test_anti_loop.py`, ce document. L01-L05 intacts, aucune migration.

## Contrat

Projection consultative de stagnation sur un seul snapshot engagé L01. Les états effectifs L03 sont reconstruits à partir du préfixe d'événements précédant chaque reçu visible, à l'heure UTC du reçu, puis au snapshot courant. Un préfixe intra-transaction n'est pas un checkpoint historique indépendant : le producteur doit placer le reçu après les événements du résultat qu'il décrit. Aucun effet externe, aucune écriture. Un échec de projection ou de validation refuse le rapport entier.

Namespace `attempt:` : décision immuable version 1, sans expiration, remplacement ni référence de preuve. Valeur exacte `task` (clé L03), `ordinal` (entier positif), `action` (chaîne non vide, identité exacte fournie par l'hôte). Clé `attempt:<digest(task)>:<ordinal>`. Les ordinaux visibles par tâche commencent à 1 et sont contigus dans l'ordre du journal; l'heure ne peut régresser. Les reçus futurs sont ignorés à l'heure demandée; un préfixe visible incohérent est refusé. Une tâche absente au préfixe du reçu est refusée. Un reçu n'est pas une preuve de l'action décrite ni une autorisation.

Le premier reçu fixe le périmètre de crédit (tâche et fermeture transitive des dépendances connues) et la référence initiale, sans crédit. Les reçus ultérieurs ne créditent qu'une augmentation stricte de l'ensemble des tâches effectivement complètes dans ce périmètre, sans perte simultanée et avec au moins une clé jamais observée complète. Les clés déjà observées ne regagnent pas de crédit après invalidation. Les nouvelles dépendances hors périmètre ne donnent pas de crédit. Un crédit remet à zéro la série stagnante et la fenêtre d'actions, mais jamais le compteur cumulatif. Les changements de checkpoint, d'identifiant ou d'horloge seuls ne créent pas de crédit. La disparition d'un signal de boucle ne prouve pas que l'agent a progressé. Le diagnostic courant signale aussi l'état effectif L03 de la tâche.

Quatre limites explicites positives, sans défaut : tentatives cumulatives par tâche, tentatives stagnantes depuis dernier crédit, période maximale d'un motif et nombre total de reçus visibles. Détection du plus petit motif terminal répété deux fois (période 1 : répétition; période >=2 : cycle). Les motifs utilisent l'identité textuelle exacte, non une similarité sémantique. Les limites sont des signaux consultatifs, pas des réservations d'exécution. Aucun seuil de production calibré. Le plafond de reçus refuse le calcul des projections historiques au-delà de la limite mais ne borne ni la lecture initiale du journal ni le coût de chaque projection. Pas de raccord ni de modification L02/L05.

## Admission préalable

Vérifier le SHA-256 du patch, parent et arbre exacts, trois ajouts uniquement. Commit candidat distinct dans une copie locale isolée sans remote; consigner SHA/arbre. Admission exacte du SHA et du protocole sous la garde Debian WSL2 existante, cinq verrous, file exclusive, hors réseau et plafonds CPU/RAM/temps/disque déjà approuvés. Si non admis : BLOCKED, aucune exécution. Ne pas élargir la garde. Aucun push, Actions, fusion, publication, calcul distant, action réelle ou frais.

## Après admission seulement

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_anti_loop
```

Vérifier SHA/arbre/propreté avant exécution, délai via relais existant. Attendu non acquis : 14 méthodes ciblées, exit 0. Une passe seulement; aucun discover ni relance L01-L05 (imports de fixtures uniquement). Consigner commandes, journal SHA-256, environnement, CPU, RSS, pic cgroup, swap/OOM et état Git final. Fixtures synthétiques uniquement.

## Limites

Pas d'authentification des reçus, pas d'admission atomique ni de preuve d'exécution. Les actions omises, renommées ou les tâches recréées sous une nouvelle clé peuvent échapper aux signaux. Les crédits structurels L03 ne prouvent pas la vérité ni la pertinence sémantique, et une première réussite déjà visible au premier reçu sert uniquement de référence. Le périmètre fixe peut sous-estimer une progression légitime après changement d'objectif. La reconstruction par préfixe répète des scans de l'historique; aucun coût global borné, aucune mesure de qualité LLM, de réduction de boucles réelles ni de résistance aux coupures électriques. Aucun arbitrage de vérité ou action autonome.
