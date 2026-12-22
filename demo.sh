#!/usr/bin/env bash
# The whole flow on the sample files. No API key needed: the Kiln Yard mapping was written by hand.
set -u
DIR=$(mktemp -d); trap 'rm -rf "$DIR"' EXIT
r() { echo; echo "\$ rentroll $*"; python -m rentroll.cli --db "$DIR/demo.duckdb" --mappings "$DIR/mappings" "$@"; }
mkdir -p "$DIR/mappings" && cp samples/kiln_yard_mapping.json "$DIR/mappings/145d4e2df8b5.json"
id() { python -c "import sys; from rentroll.reader import read; print(read(sys.argv[1]).sha256[:8])" "$1"; }

r approve 145d4e2df8b5 --by mayhur
r load samples/kiln_yard.xlsx --property "Kiln Yard" --as-of 2026-09-30
r release "$(id samples/kiln_yard.xlsx)" --by mayhur
r trace --property "Kiln Yard" --unit "Unit 1"
r reconcile samples/kiln_yard_invoices_q4.csv --property "Kiln Yard"
r load samples/kiln_yard_december_broken.xlsx --property "Kiln Yard" --as-of 2026-12-31
r release "$(id samples/kiln_yard_december_broken.xlsx)" --by mayhur
exit 0
