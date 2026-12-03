# ACO 0.1.0a2 — distribution alpha privée

Ne pas utiliser comme une version de production. Le moteur local expose quatre outils MCP consultatifs en lecture seule. Il ne constitue ni un connecteur ChatGPT hébergé, ni un modèle, ni une mémoire automatique. Qualification L16-A : 426/426 tests distincts sur la copie reconstruite sous Linux, Python 3.13.5, SQLite 3.46.1 ; aucune attestation intégrale de l'arbre GitHub. Aucun résultat réel sur les hallucinations. Windows et macOS non qualifiés.

## Intégrité et installation

Comparer d'abord le SHA-256 de l'archive avec l'empreinte communiquée séparément par une source de confiance. Extraire uniquement cette archive vérifiée dans un dossier neuf. Vérifier son contenu avec `python bundle.py verify .` depuis ce dossier, en comparant aussi l'empreinte du manifeste affichée avec celle communiquée séparément. Le manifeste n'est pas une signature ; une archive et un manifeste remplacés ensemble ne sont pas authentifiés par leur seul contenu. Les empreintes du wheel et des journaux sont également figées dans le vérificateur.

Sur Linux, avec Python 3.13.5 et pip disponibles, depuis le dossier extrait :

```sh
python -m venv .venv-a2
.venv-a2/bin/python -m pip install --no-index --no-deps ai_context_optimizer-0.1.0a2-py3-none-any.whl
.venv-a2/bin/aco --version
```

Exécuter la vérification d'intégrité avant de créer les environnements dans ce dossier (elle refuse tout fichier supplémentaire). Le CLI doit afficher `aco 0.1.0a2`. Les dépendances d'exécution du moteur sont dans la bibliothèque standard. La qualification expérimentale complète nécessite d'autres outils de test, non inclus.

## Configuration et utilisation

Un hôte de confiance doit fournir un journal SQLite ACO existant. Les données ne sont pas fournies dans cette archive. Ne pas créer de journal de production pour un simple essai. Utiliser les chemins absolus et une date UTC canonique :

```sh
.venv-a2/bin/aco config --root /absolute/journal --project demo --source-epoch demo-v1 --as-of 2026-01-01T00:00:00.000000Z > session-a2.json
.venv-a2/bin/aco mcp --config session-a2.json
```

La seconde commande attend des messages JSON-RPC sur stdin ; configurer le client MCP compatible avec le chemin absolu du CLI et les arguments `mcp --config /absolute/session-a2.json`. Ne pas exposer directement ce serveur sur Internet. `describe`, `lookup`, `audit`, `inspect` sont consultatifs ; les données manquantes ou périmées ne sont pas des faits. Redémarrer la session après toute modification du journal. Ne pas partager un journal confidentiel avec un client non approuvé.

## Retour arrière

Arrêter l'assistant et les processus utilisant le journal. Avant une mise à jour réelle, sauvegarder le journal via un mécanisme SQLite cohérent ou une copie hors activité de tous les fichiers nécessaires ; vérifier la restauration séparément. Conserver l'environnement antérieur, ne jamais écraser ses fichiers ni supprimer le journal. L'alpha a1 est incluse pour un retour logiciel contrôlé :

```sh
python -m venv .venv-a1
.venv-a1/bin/python -m pip install --no-index --no-deps ai_context_optimizer-0.1.0a1-py3-none-any.whl
.venv-a1/bin/aco --version
.venv-a1/bin/aco mcp --root /absolute/journal --project demo --source-epoch demo-v1 --as-of 2026-01-01T00:00:00.000000Z
```

a1 ne comprend pas `--config` : rétablir l'ancienne commande du client. Le retour a2 vers a1 a uniquement été testé sur un journal synthétique inchangé, via les deux CLI en lecture seule. Aucun retour de migration de données, de cache ou de schéma futur n'est garanti. En cas de doute, tester sur une copie et ne pas modifier les données originales. Aucun service n'est installé automatiquement ; aucun accès réseau ni déploiement n'est nécessaire pour ces commandes.
