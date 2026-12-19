set -eu
umask 077
cd "$(dirname "$0")/../.."
o=build/product25
p=build/wselob-venv/bin/python
ctest --test-dir build/product24/release -j 3 --output-on-failure
node website/check_engine.cjs build/product24/release
for check in window reliability dashboard lab calendar sensitivity shifts timing visibility; do node "website/check_$check.cjs"; done
node website/check_rivals.cjs build/product24/release
"$p" -B website/check_bundle_failures.py
"$p" -B website/check_recovery.py
"$p" -B tools/test_workspace.py
