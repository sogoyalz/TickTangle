set -eu
umask 077
cd "$(dirname "$0")/../.."
for name in extract tier; do
 flags=(-DNDEBUG)
 if [[ $name = tier ]]; then flags=(-DTT_TIER_DIAGNOSTIC); fi
 clang++ -std=c++20 -O3 "${flags[@]}" -Iinclude -I/opt/homebrew/include build/product26/index.cpp research/native/inventory.cpp src/decoder/{framing,gzip_archive,itch_header,itch_message,order_delta,session_registry}.cpp /opt/homebrew/lib/libzstd.a -lz -o build/product26/$name
done
