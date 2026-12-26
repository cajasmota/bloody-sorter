#!/bin/bash
# tools/check.sh   Check and test the library.
cd "$(dirname "$0")/.." || exit 1; set -eo pipefail
BLOOD="${BLOOD:-blood}"
$BLOOD check 2>&1 | tail -1
$BLOOD test 2>&1 | tail -1
