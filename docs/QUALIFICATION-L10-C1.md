# L10-C1 — qualification ciblée

Base : sources L01 à L10-B intactes. Python standard et SQLite, fixtures
synthétiques exclusivement. Exécuter `python -B -m unittest -v tests.test_chunked`
une fois, après admission exacte si sur le PC. L01 recover est un oracle sur
les nouvelles fixtures, aucune ancienne suite n'est relancée. Conserver le
journal, le code de sortie, versions, mesures CPU/RAM, SHA du patch et du commit.

Le job fige un checkpoint et une horloge; chaque tranche engage atomiquement
le curseur et les dernières révisions visibles. Le résultat complet est
historique, pas une attestation de fraîcheur. Les nouvelles écritures nécessitent
un autre job. Les budgets couvrent lignes décodées et octets utiles, non le coût
physique SQLite ni la RAM. Stockage local et journal append-only de confiance;
les ancres ne vérifient pas tous les anciens événements. La projection finale
charge l'état compact sous ses propres limites. Pas d'anti-boucle ni de rapport
L10-B fractionné dans ce lot. Pas de purge automatique des jobs ni de limite
cumulative de disque; prévoir quotas et cycle de vie séparément. Aucun réseau,
service externe, push, Action GitHub ou frais.
