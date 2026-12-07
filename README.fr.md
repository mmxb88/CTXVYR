<p align="center"><img src="assets/readme/hero.svg" alt="CTXVYR — ingénierie locale du contexte" width="100%"></p>

<p align="center"><b>Espace de recherche et développement</b></p>
<p align="center"><a href="README.md">English</a> · <a href="https://github.com/mmxb88/CTXVYR-public">Produit public et téléchargements</a> · <a href="docs/ROADMAP.md">Feuille de route</a> · <a href="LICENSE">MIT</a></p>

CTXVYR (anciennement AI Context Optimizer) est un projet d'ingénierie locale et d'intégrité du contexte pour agents IA. Il vise à conserver la continuité des projets grâce à un journal transactionnel, une récupération bornée, une traçabilité des preuves et une reprise validée.

Ce dépôt contient les travaux de développement et une synchronisation partielle des sources. Les distributions et preuves reproductibles sont disponibles dans le [dépôt produit](https://github.com/mmxb88/CTXVYR-public).

## Priorité actuelle

Plugiciel MCP distant pour ChatGPT, Claude, Gemini, Qwen, DeepSeek, Kimi, GLM, ERNIE et les assistants compatibles. Développement de l'exécutable Windows suspendu. Réutiliser le moteur existant, qualifier le transport distant, l'isolation des utilisateurs et les clients avant soumission aux répertoires. Aucun connecteur distant ni approbation à ce jour. [Critères de publication](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-plugin-roadmap.md).

[Matrice des plateformes ciblées](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/agent-platform-matrix.md).

## Commencer

Pour utiliser CTXVYR plutôt que consulter le code, choisissez un parcours dans le dépôt produit :

- [Démonstration graphique Windows](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.fr.md#démonstration-graphique-windows) — trois scénarios synthétiques.
- [Préversion Linux R192](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.fr.md#préversion-linux-r192) — préparation et installation contrôlées.
- [Pilote MCP](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.fr.md#pilote-mcp) · [Alpha PyPI](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.fr.md#alpha-pypi).

[Guide pas à pas](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/start-here.fr.md). Les instructions d'utilisation sont centralisées dans le dépôt produit pour éviter les divergences.

## 01 — Objectifs scientifiques et techniques

- Préserver les objectifs et contraintes sans transformer les hypothèses en faits.
- Respecter les budgets de contexte ou signaler leurs limites.
- Reprendre le dernier état validé sans rejouer les opérations non confirmées.
- Séparer la connaissance enregistrée des autorisations d'exécution.

## 02 — Architecture et continuité

<img src="assets/readme/architecture.svg" alt="Journal, récupération, vérification et résultat" width="100%">

<p align="center"><img src="assets/readme/context-continuity.gif" alt="Illustration : enregistrer, récupérer et reprendre" width="720"></p>

*Illustrations conceptuelles, pas des captures d'exécution.*

Le périmètre historique repose sur Python, SQLite, des connaissances versionnées et séparées par projet. L'interface MCP locale reste expérimentale. Les documents et le journal sont des données, jamais des permissions.

## 03 — Vérification structurée

<p align="center"><img src="assets/readme/response-verification.gif" alt="Une valeur conforme est acceptée et une valeur inventée refusée" width="720"></p>

*Exemple pédagogique fondé sur les [preuves du routeur Windows original](https://github.com/mmxb88/CTXVYR-public/blob/main/experimental/windows-native-r192/windows-real-router-evidence.json), et non une garantie générale de vérité.*

## 04 — Distributions et preuves

| Axe | État et périmètre |
| --- | --- |
| Linux R192 | [Préversion et qualification](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/r192-preview.md). 204 contrôles du candidat original ; acquisition épinglée et installation neuve vérifiées séparément sous Debian WSL2 x86-64 / Python 3.13.5. |
| Windows natif | [Routeur supervisé](https://github.com/mmxb88/CTXVYR-public/blob/main/experimental/windows-native-r192/windows-integrated-router-evidence.json), 8/8 tests synthétiques. |
| Démo graphique Windows | [Kit et guide](https://github.com/mmxb88/CTXVYR-public/tree/main/dist/windows-router-preview), 8/8 tests graphiques automatisés. Pas d'installation complète. |
| PyPI | [Alpha 0.1.0a6.post1](https://pypi.org/project/ctxvyr/0.1.0a6.post1/), distribution expérimentale distincte. |

Ces évaluations ont des périmètres différents. La sécurité de production, les gains universels de tokens, la précision cognitive générale et les distributions complètes Windows/macOS restent non qualifiés.

## 05 — Références

[Feuille de route](docs/ROADMAP.md) · [Architecture](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/architecture.md) · [Sécurité et limites](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/security.md) · [Notes R192](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/r192-release-notes.md)

[README historique conservé](docs/README-history-2026-12-06.md).

---

Créé par **Maher Daoud Brikci** · Copyright (c) 2026 · [Licence MIT](LICENSE)
