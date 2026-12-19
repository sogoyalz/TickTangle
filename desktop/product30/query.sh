set -eu
umask 077
cd "$(dirname "$0")/../.."
clang++ -std=c++20 -O3 -Wall -Wextra -Iinclude -I/opt/homebrew/include build/product30/query.cpp src/orderbook/order_book.cpp src/decoder/{itch_header,itch_message,order_delta}.cpp /opt/homebrew/lib/libzstd.a -lz -o build/product30/query
