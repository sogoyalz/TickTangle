#pragma once
#include <CommonCrypto/CommonDigest.h>
#include <string>
#include <stdexcept>

inline unsigned owner(std::string symbol, unsigned mask) {
  symbol.erase(symbol.find_last_not_of(' ') + 1);
  if (symbol.empty())
    throw std::runtime_error("empty symbol");
  auto key = "1729:XNAS:" + symbol;
  unsigned char digest[CC_SHA256_DIGEST_LENGTH];
  CC_SHA256(key.data(), static_cast<CC_LONG>(key.size()), digest);
  return digest[7] & mask;
}
