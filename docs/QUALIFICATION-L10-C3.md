# L10-C3 — rejeu mono-parcours expérimental

Nouveau chemin opt-in `SingleScanLoops`, stockage distinct v2. Pour des reçus visibles globalement non décroissants en UTC, chaque ligne source est décodée une fois par job achevé; les révisions futures restent en attente et sont activées par numéro de séquence. Un recul global exige le chemin L10-C2, sans publier de rapport partiel. Ce chemin reste historique et consultatif. Les projections compactes et scans des événements futurs restent potentiellement coûteux. Pas de raccordement unifié ni plafond physique CPU/RAM dans ce lot.

Qualification synthétique ciblée : `PYTHONDONTWRITEBYTECODE=1 python -m unittest -v tests.test_single_scan`. Aucun ancien lot relancé. L06 et L10-C2 servent d'oracles seulement sur les nouvelles fixtures. Consigner le journal, le code de sortie et l'environnement. Une qualification PC reste soumise à la garde et au SHA exact.
