#!/bin/bash
# tools/check.sh   Check and test the library, then build and check the example.
cd "$(dirname "$0")/.." || exit 1; set -eo pipefail
python3 tools/limits.py
BLOOD="${BLOOD:-blood}"
$BLOOD check 2>&1 | tail -1
$BLOOD lint 2>&1 | tail -1
$BLOOD test 2>&1 | tail -1

cleanup() { rm -f example-bin; }
trap cleanup EXIT
$BLOOD build bloody_sorter.example.main -o example-bin
diff -u example/expected.txt <(./example-bin)
