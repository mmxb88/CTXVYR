# V0.1-L02 — proposition, non exécutée

Parent exact attendu : `8e2de967fce0c2ae7a85383468f0906b3eeaeb98`, arbre parent `c8a8f27910509f708de5c4403862a5fadfa1b2c4`. L01 inchangé. Nouveau module `aco/context.py`, tests `tests/test_context.py`, ce protocole. Aucun changement de schéma ou dépendance. API locale uniquement. Toutes les entrées critiques courantes (objectifs/contraintes) et leur fermeture de preuves sont indivisibles. Une entrée critique expirée à l'horloge explicite ou une preuve nécessaire indisponible bloque. Les révisions futures ne sont pas courantes. Les entrées facultatives sont triées par type, clé, ID; sélection gloutonne déterministe et fermeture transitive. Une preuve peut être incluse indépendamment d'un fait omis. L'enveloppe JSON canonique ASCII est comptée intégralement en octets, pas en tokens; les compteurs d'omission et de non-étayage sont inclus. Aucune troncature de champ ni promotion d'hypothèse. Les données restent non privilégiées. Le contexte ne constitue pas une autorisation d'agir. Un journal vide peut produire une enveloppe vide, pas une autorisation.

## Admission

Vérifier le patch SHA-256 communiqué, le parent et son arbre exacts, les trois nouveaux chemins, l'absence de remote et de workflow déclenché. Préparer un commit local dans une copie isolée du parent qualifié; consigner SHA et arbre. Aucun push. L'admission L01 ne vaut pas pour L02 : vérifier si le SHA/protocole L02 est admis sous la garde existante et les cinq verrous, file exclusive, réseau effectivement isolé, plafonds CPU/RAM/temps et disque existants. Ne modifier ni élargir la garde. Si l'admission manque ou impose un élargissement, BLOCKED, zéro test. Aucune commande de qualification avant admission.

## Qualification ciblée, après admission seulement

Dans la copie propre du SHA admis, sous la garde existante :

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
git rev-parse HEAD HEAD^{tree}
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
/usr/bin/time -v python3 -B -m unittest -v tests.test_context
```

Vérifier préalablement les sorties Git, appliquer le plafond temporel existant via le relais. Ne pas utiliser discover ni relancer tests.test_journal (seules ses fonctions de fixtures sont importées). Attendu : neuf méthodes ciblées, exit 0; aucune affirmation anticipée. Consigner commandes, SHA/arbre, versions, durée, CPU, RSS, pic cgroup, swap/OOM, journal SHA-256, état Git final. Une seule passe initiale, aucun calcul distant ni dépense. Conserver les preuves localement.

## Limites

Le code utilise recover() de L01, qui charge tout l'historique. La fermeture et les encodages répétés sont également non bornés en temps/mémoire à grande échelle; le budget porte exclusivement sur la sortie. Aucune optimisation de tokens ni preuve de qualité LLM. Sélection par priorité statique, pas pertinence sémantique ni optimum de remplissage. Les omissions sont comptées mais non listées; l'historique demeure disponible dans le journal. Les entrées futures sont exclues de l'état courant et du compteur d'omissions. Pas de CLI, aucune exécution d'action, aucun test de coupure électrique. Le lot ne prétend pas qualifier V0.1 entièrement.
