#!/bin/sh
set -eu
P="$1"; D=$(pwd)
"$P" -B unix_guard.py "$P" -B -c "import sys,unittest;sys.path[:0]=['$D','$D/tests'];s=unittest.defaultTestLoader.loadTestsFromNames(['test_peer_route.Tests','test_cutover.Tests','test_migration.Tests']);sys.exit(not unittest.TextTestRunner(verbosity=2).run(s).wasSuccessful())"
for i in 1 2; do
 "$P" -B unix_guard.py "$P" -B -c "import sys;sys.path[:0]=['$D','$D/tests'];import integration,asyncio;asyncio.run(integration.main())" > "repro-$i.json" 2> "repro-$i.log"
done
