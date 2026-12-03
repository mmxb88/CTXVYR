# V0.1-L05 — candidat non exécuté

Parent attendu `bfd2d8e61fb7a075f35dab6f1e64457e024b0368`, arbre `2bbfcf7476e6c08983fb64561a1f28997c648aca`. Trois ajouts : `aco/reflection.py`, `tests/test_reflection.py`, ce document. L01-L04 inchangés, aucune migration ni dépendance externe.

## Contrat

Projection consultative à partir d'un seul snapshot récupéré via L01 et transmis à L04. Identité du conflit : coordonnées exactes scope/subject/predicate. Empreinte de base : coordonnées, catégorie et alternatives L04 (valeurs, identifiants, types, sources, références de preuves transitives). Horloge, checkpoint, événements sans rapport et reçus de réexamen ne modifient pas à eux seuls cette empreinte. Une révision ou une modification de composition peut modifier la base; ce n'est pas une preuve nouvelle ni une amélioration sémantique. Une base déjà enregistrée n'est pas reproposée. Chaque coordonnée a un plafond cumulatif configurable même quand sa base change, et chaque projection a un plafond de propositions. Limites obligatoires injectées par l'appelant, sans défaut; aucune calibration de production. Priorité déterministe : conflits entre faits, fait/hypothèse, hypothèses, puis coordonnées. Les conflits différés restent visibles. Les exclusions L04 sont recopiées; un conflit disparu n'est pas déclaré résolu.

Le namespace `review:` est réservé aux décisions immuables de compte rendu: clé `review:<digest(coordinate)>:<basis>`, version 1, sans expiration ni remplacement, valeur `coordinate` (liste de trois chaînes), `basis` (SHA-256 hex minuscule), `outcome` (`inconclusive` ou `reviewed`). Un reçu compte pour une base unique, quel que soit le nombre de checkpoints idempotents. Un reçu mal formé visible provoque un refus; les reçus futurs ne sont pas comptés à l'heure choisie. Le planificateur ne crée aucun reçu, ne valide pas sa vérité, n'exécute aucune action, ne sélectionne aucun gagnant et ne corrige pas le journal. L'absence de reçu ne démontre pas l'absence d'un réexamen. Le futur orchestrateur devra sérialiser l'admission, revalider le snapshot, garantir la provenance des reçus et gérer atomiquement les réservations et interruptions. Sans cette intégration, les plafonds portent seulement sur les propositions et les reçus visibles, pas sur des exécutions concurrentes ou répétées. Ne pas interpréter un reçu comme une permission; aucun déclenchement autonome. Changer les limites, les coordonnées ou l'heure de référence peut changer le plan; pas de politique de production figée dans ce lot.

## Admission préalable

Vérifier SHA-256 du patch, parent et arbre exacts, trois ajouts seulement. Préparer un commit local distinct dans une copie sans remote; consigner SHA/arbre. Admission exacte du SHA et du protocole sous la garde existante Debian WSL2, cinq verrous, file exclusive, hors réseau et plafonds CPU/RAM/temps/disque déjà approuvés. Si non admis : BLOCKED, aucune exécution. Ne pas élargir la garde. Aucun push, Actions, fusion, publication, calcul distant, action réelle ou frais.

## Après admission seulement

Dans la copie propre du SHA admis sous la garde locale :

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_reflection
```

Vérifier SHA/arbre/propreté avant exécution. Plafond de temps via relais existant. Attendu non acquis : 14 méthodes ciblées, exit 0. Une passe seulement, ni discover ni relance L01-L04; imports de fixtures sans exécution des suites précédentes. Consigner commandes, environnement, journal et SHA-256, CPU, RSS, pic cgroup, swap/OOM, état Git final. Fixtures synthétiques seulement.

## Limites

Pas d'arbitrage de vérité, de révision autonome, de compréhension du texte libre, de preuve de non-répétition d'actions réelles ni de coordination multi-processus. Le journal n'authentifie pas les reçus et n'impose pas le namespace à l'écriture; la projection refuse les formats invalides visibles mais ne prouve pas qu'un reçu correspond à un réexamen historique réel. Historique et rapport entiers chargés en mémoire, coût et taille de sortie non bornés. Les plafonds ne couvrent pas toutes les coordonnées sur une durée illimitée; le nombre de propositions par appel est borné, non le nombre d'appels. Pas de raccord L02/L03, aucune mesure de qualité LLM, de réduction des hallucinations ni de résistance aux coupures électriques.
