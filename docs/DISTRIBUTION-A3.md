# ACO 0.1.0a3 — alpha privée

Cette distribution remplace a2 pour les essais privés. Elle contient a3 et a2 (retour arrière), le vérificateur, les journaux et le rapport de qualification ciblée. Elle n'est pas signée et n'est pas une version de production. ACO ne fournit ni modèle ni connecteur ChatGPT hébergé.

Comparer le SHA-256 du ZIP avec l'empreinte communiquée par un canal de confiance avant extraction dans un dossier neuf. Depuis ce dossier, lancer `python bundle.py verify .` et comparer également l'empreinte du manifeste affichée. Ne pas exécuter un vérificateur provenant d'une archive non authentifiée. La vérification refuse les fichiers supplémentaires : la faire avant l'installation, et conserver l'extraction intacte.

Sous Linux, avec Python et pip disponibles, installer dans un environnement distinct (ici dans le dossier parent) :

```sh
python -m venv ../aco-a3
../aco-a3/bin/python -m pip install --no-index --no-deps ai_context_optimizer-0.1.0a3-py3-none-any.whl
../aco-a3/bin/aco --version
```

Le CLI doit afficher `aco 0.1.0a3`. Un hôte de confiance fournit le journal existant. Configurer la session avec des chemins absolus :

```sh
../aco-a3/bin/aco config --root /absolute/journal --project demo --source-epoch demo-v1 --as-of 2026-01-01T00:00:00.000000Z > ../session-a3.json
../aco-a3/bin/aco mcp --config ../session-a3.json
```

La commande MCP attend les messages JSON-RPC sur stdin. Les quatre outils sont consultatifs, en lecture seule. Arrêter le client avant tout changement de version et sauvegarder les données par une méthode SQLite cohérente. Pour revenir à a2, conserver ou créer un environnement distinct, installer le wheel a2 avec `--no-index --no-deps`, puis rétablir le chemin absolu de son CLI. Ne pas écraser le journal ni réutiliser un processus déjà fermé. Le retour a2/a3/a2 n'a été vérifié que sur un journal synthétique avec des requêtes valides ; a2 ne contient pas le durcissement L16-E, donc éviter les clients non fiables avec cette version. Aucune migration de données n'est qualifiée. Pas de garantie Windows/macOS natifs, SDK tiers, versions MCP plus récentes ou efficacité contre les hallucinations.
