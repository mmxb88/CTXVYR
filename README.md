# CTXVYR (formerly AI Context Optimizer)

Local-first context continuity and cognitive integrity engine for AI agents. Moteur local de continuité et d'intégrité du contexte pour agents IA.

**Official public documentation, downloads and project status / Documentation, téléchargements et état du projet :** https://github.com/mmxb88/CTXVYR-public

**Latest experimental development / Derniers travaux expérimentaux :** [R192 consolidated Linux preview status](https://github.com/mmxb88/CTXVYR-public/blob/main/docs/r192-preview.md). The lightweight R192 experimental Linux distribution is now published: [download ZIP](https://github.com/mmxb88/CTXVYR-public/releases/download/r192-linux-preview/CTXVYR-R192-distribution-preview.zip) · [public prerelease](https://github.com/mmxb88/CTXVYR-public/releases/tag/r192-linux-preview). The original bundled offline archive remains local; live acquisition of pinned third-party wheels is not yet qualified. The publicly available PyPI alpha and standalone Linux pilots are separate distributions. Development source synchronization is partial; not a production certification.

## Original project scope / Périmètre initial

Moteur local de continuité pour agents IA : conserver l’objectif et les contraintes, séparer faits et hypothèses, et reprendre au dernier état validé. Le moteur complète le modèle; il ne prétend ni remplacer son jugement ni éliminer les hallucinations.

**Cadrage initial historique (ne décrit pas l'état actuel).** Le projet a commencé avec Python et SQLite, hors réseau, sur des données synthétiques et sans dépendance à un fournisseur de modèles.

## Premier lot : V0.1, journal de mémoire

- Journal transactionnel, isolé par projet, avec objectifs, contraintes, faits, hypothèses, artefacts, preuves et décisions versionnées.
- Provenance, horodatage et filiation des révisions; le remplacement ou l’expiration d’un fait ne transforme pas une hypothèse en fait vérifié.
- Reprise au dernier point de contrôle validé. Une action non confirmée reste en attente et n’est pas rejouée automatiquement.
- Reconstruction déterministe des éléments critiques; si le budget est insuffisant, signaler explicitement la limite plutôt que supprimer une contrainte.
- La mémoire et ses documents sont des données, jamais une source de permissions ou d’instructions privilégiées. Aucun outil externe n’est exécuté dans cette version.

Voir [la feuille de route](docs/ROADMAP.md) pour les invariants, la validation et les jalons.
