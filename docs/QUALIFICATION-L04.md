# V0.1-L04 — candidat non exécuté

Parent attendu `6a0a3b108cb1c4929b608207e646617935015a21`, arbre `8d123b3282c7dc69f8a830b882e864e7c5613916`. Trois ajouts seulement : `aco/contradictions.py`, `tests/test_contradictions.py`, ce document. L01-L03 inchangés. Aucune migration ni dépendance externe.

## Contrat

Projection en lecture seule de l'unique snapshot `Journal.recover(as_of=...)`. Namespace `claim:` réservé aux faits et hypothèses structurés, valeur exacte `scope`, `subject`, `predicate`, `value`. Les trois coordonnées sont des chaînes non vides, comparées exactement, sans normalisation linguistique. Le producteur doit réserver ce format aux prédicats à valeur unique dans une portée explicite (incluant période, unité, version ou conditions si pertinentes). Valeurs scalaires str/int/bool, distinction par JSON canonique (true distinct de 1). Les identifiants métier représentent des lignées d'affirmations distinctes, pas les coordonnées. Pas d'inférence sur les textes libres ni les objectifs. Pas de fallback vers les versions anciennes, pas d'affirmations futures, expiration et preuves transitives vérifiées. Une hypothèse avec une référence de preuve devenue indisponible est exclue du comparateur mais pas effacée ni promue; son ID reste dans `excluded`. Une hypothèse sans preuve reste admissible comme hypothèse. Un format réservé courant mal formé provoque un refus explicite. Un désaccord ne sélectionne aucun gagnant et ne change pas le journal. Une preuve intègre n'est pas une preuve de vérité; `fact_conflict` signifie uniquement valeurs incompatibles déclarées comme faits avec références actives. Les exclusions ne constituent pas des contradictions résolues.

## Admission préalable

Vérifier l'empreinte du patch, parent et arbre exacts, trois ajouts seuls. Préparer dans une copie locale sans remote un commit distinct, consigner SHA/arbre. Admission exacte du SHA et du protocole sous la garde existante Debian WSL2, cinq verrous, file exclusive, hors réseau et plafonds CPU/RAM/temps/disque déjà approuvés. Si non admis, BLOCKED, zéro exécution. Ne pas élargir la garde. Aucun push, Actions, fusion, publication, calcul distant ou frais.

## Après admission seulement

Dans la copie propre du SHA admis sous la garde locale :

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_contradictions
```

Vérifier SHA/arbre/propreté avant exécution. Plafond de temps via relais existant. Attendu non acquis : 12 méthodes ciblées, exit 0. Une passe, ni discover ni relance L01-L03; les fixtures importées de L01 ne sont pas sa suite de tests. Consigner commandes, environnement, journal et SHA-256, CPU, RSS, pic cgroup, swap/OOM, état Git final. Fixtures synthétiques seulement.

## Limites

Pas de compréhension sémantique, d'équivalence d'unités, de normalisation des alias, de logique temporelle au-delà des révisions/expirations, ni d'arbitrage de vérité. Deux valeurs distinctes peuvent être compatibles si la portée ou le prédicat est mal spécifié. Les preuves de provenance ne sont pas authentifiées. Aucun raccord au contexte L02 ou à la progression L03 : le rapport doit être consulté explicitement; son absence ne signifie jamais absence de contradiction. Une projection peut devenir obsolète après lecture, n'autorise aucune action. Snapshot entier et fermetures de preuves répétées, sortie non bornée, aucun coût garanti. Aucune mesure de qualité LLM, de réduction des hallucinations, ni de résistance aux coupures électriques.
