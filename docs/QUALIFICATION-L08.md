# L08 — rapport intégré consultatif (candidat non exécuté)

Parent attendu : commit L07 qualifié, préfixe rapporté `25cfc2e`.
Le SHA Git complet et l'arbre doivent être obtenus du PC et vérifiés avant
application/admission. L07 original SHA-256 :
`fe01d03a05b48deebf673441c38e2ee7bf6e119003e485e32536700a545ad20d`.
La filiation L07 doit être celle de L06
`517b6a87cf971276c3b8da74fdb93c2d3d4c3b46`. Ne pas substituer un autre parent.

Trois ajouts seulement : `aco/stability.py`, `tests/test_stability.py`,
`docs/QUALIFICATION-L08.md`. Aucun changement à L01–L07 ni au schéma.

## Admission et exécution

1. Vérifier SHA-256 du patch reçu, parent/arbre exacts, état propre et
   empreintes des fichiers antérieurs. Appliquer dans une copie locale isolée,
   sans remote. Vérifier les trois ajouts, créer le commit distinct, relever
   SHA/arbre/parent complets. Aucun fichier antérieur modifié.
2. Avant toute exécution, obtenir admission exacte du candidat sous le profil
   déjà approuvé, cinq verrous, file exclusive, réseau isolé et plafonds
   CPU/RAM existants. Ne pas étendre la garde. Si impossible : BLOCKED.
3. Une seule passe dans cette garde, depuis la racine du candidat :

   ```sh
   /usr/bin/time -v python3 -B -m unittest -v tests.test_stability
   ```

   Attendu : 11 méthodes, exit 0. Aucun ancien test relancé ; les imports
   de fixtures et les appels aux fonctions précédentes font partie de L08.
   Les valeurs de budgets sont exclusivement synthétiques.
4. Conserver le journal complet, son SHA-256, versions Python/SQLite,
   exit code, durées, CPU cgroup, pic mémoire cgroup, RSS, swap/OOM et
   vérification finale de l'arbre. En cas d'échec, conserver l'original,
   transmettre le diagnostic et ne pas réexécuter automatiquement.

## Invariants et limites

Les diagnostics L03–L05 examinent le snapshot admis, indépendamment des
omissions optionnelles L02. L07 utilise une seconde lecture bornée ; toute
divergence d'identité projet/checkpoint/curseur/temps invalide le rapport.
Cette égalité repose sur le journal append-only de confiance ; elle n'est
pas une preuve contre une réécriture externe de SQLite ni une réservation.
Un commit ultérieur peut rendre le rapport périmé dès sa restitution.
Chaque lecture a ses propres plafonds L07 (au plus deux lectures) ; les
projections supplémentaires et la sérialisation ne sont pas globalement
bornées en CPU/RAM. Le budget rapport borne uniquement la sortie complète.
Le digest porte sur l'historique engagé, y compris les événements futurs ;
ce n'est ni une attestation d'authenticité ni un contrôle de confidentialité.
`no_detected_signal` n'autorise aucune action et ne prouve pas la vérité.
Aucun LLM, fournisseur, réseau, déploiement, push, fusion, Actions ou frais.
Aucune mesure de stabilité cognitive réelle ni gain revendiqué.
