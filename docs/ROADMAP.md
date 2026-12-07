# Feuille de route

## Priorité produit au 7 décembre 2026

L'expérience cible est un plugiciel intégré aux assistants IA, sans exécutable Windows. Les jalons de recherche ci-dessous restent historiques; les critères actuels de livraison et de sécurité sont centralisés dans la [feuille de route MCP distant](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-plugin-roadmap.md). Le développement Windows est suspendu; conserver les preuves et les distributions existantes. Aucun hébergement payant sans accord, aucune exposition des journaux locaux, aucun changement de licence ou de visibilité.

Cibles explicites : ChatGPT, Claude, Gemini, Qwen, DeepSeek, Kimi, GLM et ERNIE. [Matrice de qualification](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-platform-matrix.md) : distinguer connecteurs natifs, adaptateurs API et approbations de répertoires.

## V0.1 : noyau vérifiable avant tout adaptateur IA

Python standard et SQLite, un journal par projet, CLI locale minimale. Chaque entrée porte un identifiant stable, un projet, un type, un horodatage UTC, une provenance, une version et, si applicable, l'identifiant de l'entrée remplacée. Les corrections sont append-only. Les points de reprise ne référencent que des écritures engagées et vérifiables. Une preuve peut être interne ou externe : son empreinte atteste l'intégrité du contenu, pas sa vérité.

### Critères de livraison

1. Deux projets avec les mêmes identifiants métier ne partagent ni résultats ni preuves.
2. Une transaction interrompue ou des données incohérentes ne publient aucun état partiel; après redémarrage, le dernier point validé est restitué.
3. Répéter la même écriture garde un seul événement; un contenu différent au même identifiant provoque un conflit explicite.
4. Une affirmation sans preuve reste une hypothèse. Un fait périmé ou remplacé reste traçable, mais ne figure pas comme fait courant.
5. Le contexte sélectionné est déterministe à entrées, horloge et budget identiques. Les contraintes critiques ne sont jamais tronquées silencieusement.
6. Les tests utilisent uniquement des fixtures synthétiques; aucun jeton, fichier réel, réseau ou action externe.

| Jalon | Portée |
| --- | --- |
| V0.1 | Objectifs, faits, preuves, historique versionné, journal transactionnel. |
| V0.2 | Reprise, dépendances, états de tâche et détection de stagnation. |
| V0.3 | Contradictions, invalidation et vérification de provenance. |
| V0.4 | Réévaluation motivée par de nouvelles preuves, bornée et traçable. |
| V0.5 | Reconstruction sélective et accès aux sources originales. |
| V0.6 | Mesures CPU/RAM, latence et tokens, puis optimisation ciblée. |
| V0.7 | SDK et MCP via JSON-RPC; adaptateurs de modèles sans dépendance du noyau. |
| V1.0 | Évaluation indépendante, reproductibilité et essais de longue durée. |

## Qualification

Comparer le même modèle et les mêmes tâches, à configuration contrôlée, avec et sans le moteur. Mesurer la rétention critique, le mélange de projets, les affirmations non étayées, les répétitions, la reprise, les tokens transmis, la latence et le pic RSS. Cibles expérimentales à confirmer : rétention et reprise à 100 % sur le banc, zéro mélange, zéro action terminée sans preuve; >90 % de réduction des erreurs et répétitions et 60–95 % de réduction des tokens sans dégrader la qualité. Aucun de ces chiffres n'est un résultat. LongMemEval et LongMINT sont des pistes à examiner avant adoption.

Pas de GitHub Actions ni hébergement payant. Une qualification sur le PC exige un SHA exact, un protocole documenté, la couverture de la garde locale Debian WSL2 et la file séquentielle. Pas de publication ou d'intégration aux autres projets à ce stade. Rust est une option ultérieure si les mesures la justifient.
