set -eu
umask 077
cd "$(dirname "$0")/../.."
for name in extract tier; do
 flags=(-DNDEBUG)
 if [[ $name = tier ]]; then flags=(-DTT_TIER_DIAGNOSTIC); fi
 clang++ -std=c++20 -O3 "${flags[@]}" -Iinclude build/product25/extract.cpp research/native/inventory.cpp src/orderbook/order_book.cpp src/decoder/{framing,gzip_archive,itch_header,itch_message,order_delta,session_registry}.cpp -lz -o build/product25/$name
done
