# V0.1-L01 — protocole proposé, non exécuté

Base documentaire : `9c828b9e27626b5e16598cc77f19e51dfc0c0781`.

Périmètre : Python >= 3.10, bibliothèque standard, SQLite local, données fictives. Une base par projet (nom dérivé de SHA-256, identité vérifiée dans meta). Aucun adaptateur, CLI, exécuteur, réseau ni dépendance tierce. Les empreintes ne prouvent pas la vérité. Une preuve remplacée/expirée retire le fait courant, sans réécrire l'historique. L'horloge est fournie explicitement. Les champs et dates font partie de l'identité de la requête. Les événements d'une transaction peuvent référencer les preuves précédentes du même lot. Le point de reprise couvre le préfixe engagé, pas les actions réelles. Le répertoire doit être local, privé et approuvé; le cloisonnement logique ne protège pas contre un utilisateur qui modifie directement les fichiers SQLite.

## Admission obligatoire (aucune commande à lancer avant admission)

UB doit vérifier l'empreinte du patch, le SHA de base exact, l'absence de chemins en conflit et de workflows actifs/déclenchés, puis appliquer le patch dans une copie locale isolée sans remote et créer un commit candidat local. Consigner son SHA exact et l'arbre, vérifier que seuls les cinq chemins annoncés ont changé. Ne pas pousser. Faire admettre explicitement ce dépôt, ce SHA, ce protocole et le sous-processus de test par la garde Debian WSL2, puis obtenir la file séquentielle exclusive. Vérifier confinement réseau effectif, plafonds CPU/RAM/temps approuvés (sans modifier les seuils), espace disque et absence de tâche concurrente. Si un contrôle manque : BLOCKED, zéro test. Pas de privilège ni contournement.

## Qualification après admission uniquement

Depuis la copie propre et sans remote du SHA admis, sous la garde locale (les commandes ci-dessous ne constituent pas une garde):

```sh
set -eu
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
# Vérifier le SHA et l'arbre contre le manifeste d'admission.
git rev-parse HEAD
git status --porcelain
python3 -B -c 'import sys,sqlite3; print(sys.version); print(sqlite3.sqlite_version)'
# /usr/bin/time et timeout doivent déjà être disponibles et approuvés.
# Appliquer le plafond temporel validé par la garde, non un seuil inventé.
/usr/bin/time -v python3 -B -m unittest -v tests.test_journal
```

Le relais doit capturer stdout/stderr, code de sortie, durée, pic RSS et mesures cgroup si disponibles, swap/OOM, SHA Git exact, versions et SHA-256 du journal. Vérifier arbre propre après le test. Aucun envoi externe. Attendu : sept méthodes de test, code 0, dont sortie 73 contrôlée du processus enfant avant COMMIT, sans état partiel et reprise du dernier point validé. Le code 73 n'est pas un échec de la suite; toute autre sortie inattendue est un échec. Une seule passe initiale; ne pas répéter sans motif documenté.

## Limites

Pas de preuve de résistance aux coupures électriques, de vérité factuelle, de sûreté contre modification directe de la base, de robustesse à des volumes extrêmes ou de qualité LLM. Le journal lit actuellement l'historique complet en reprise et conserve les requêtes intégrales pour l'idempotence; consommation non bornée à long terme. Reconstruction sous budget, CLI, gestion d'actions en attente, corruption avancée, concurrence multiprocessus et tests de charge restent à traiter. L01 ne qualifie donc pas V0.1 intégralement. Les dates proviennent de l'appelant. Aucun test ou gain n'est acquis.
