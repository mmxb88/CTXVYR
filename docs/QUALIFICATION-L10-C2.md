# L10-C2 — Rejeu historique fractionné

Lot additionnel après L10-C1. `ChunkedLoops` fixe le checkpoint, l'horloge, la génération source et les limites L06 par projet/job. Chaque reçu visible est analysé sur son préfixe exact, même en cas de recul temporel entre tâches. Le parcours et le préfixe reprennent par tranches; le rapport L06 n'est exposé qu'à l'achèvement. Les états achevés sont historiques, non des attestations de fraîcheur ou d'autorisation.

## Qualification ciblée

Depuis une copie isolée contenant les patches L01 à L10-C1, appliquer ce patch, puis exécuter `PYTHONDONTWRITEBYTECODE=1 python -m unittest -v tests.test_chunked_loops`. Sur le PC, exiger l'admission du SHA exact et les cinq verrous; aucune Action GitHub. Fixtures synthétiques uniquement, aucun outil externe. L06 est oracle seulement sur les nouvelles fixtures; ne pas relancer les anciennes suites. Consigner empreinte du patch, version Python/SQLite, résultat, durée, CPU/RAM et journal.

## Limites

Les lectures de lignes et octets source sont bornées par appel; l'identifiant de checkpoint est compté au démarrage. Le cache JSON complet est relu et réécrit, limité en octets et en entrées; les projections de graphe sont indivisibles. Le rejeu répète les préfixes: coût total potentiellement quadratique. Pas de borne physique CPU/RAM, quota global de jobs, purge, authenticité des reçus ou résistance aux coupures électriques démontrés. Source append-only et stockage local de confiance requis. Aucun gain LLM revendiqué. Pas encore de raccord au rapport unifié L09-D.
