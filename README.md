# AI Context Optimizer

Moteur local de continuité pour agents IA : conserver l’objectif et les contraintes, séparer faits et hypothèses, et reprendre au dernier état validé. Le moteur complète le modèle; il ne prétend ni remplacer son jugement ni éliminer les hallucinations.

**État : cadrage initial.** Aucun prototype ou gain n’est validé. Le développement commence avec Python et SQLite, hors réseau, sur des données synthétiques et sans dépendance à un fournisseur de modèles.

## Premier lot : V0.1, journal de mémoire

- Journal transactionnel, isolé par projet, avec objectifs, contraintes, faits, hypothèses, artefacts, preuves et décisions versionnées.
- Provenance, horodatage et filiation des révisions; le remplacement ou l’expiration d’un fait ne transforme pas une hypothèse en fait vérifié.
- Reprise au dernier point de contrôle validé. Une action non confirmée reste en attente et n’est pas rejouée automatiquement.
- Reconstruction déterministe des éléments critiques; si le budget est insuffisant, signaler explicitement la limite plutôt que supprimer une contrainte.
- La mémoire et ses documents sont des données, jamais une source de permissions ou d’instructions privilégiées. Aucun outil externe n’est exécuté dans cette version.

Voir [la feuille de route](docs/ROADMAP.md) pour les invariants, la validation et les jalons.
