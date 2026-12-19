// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef BITCOIN_POW_RANDOMX_H
#define BITCOIN_POW_RANDOMX_H

#include <uint256.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>

class CBlockHeader;

/**
 * Dabn Coin (DBNC) proof of work: RandomX, the same "rx/0" algorithm XMRig mines on CPUs and GPUs.
 *
 * A block's ID is still the double-SHA256 of its 80-byte header, exactly as in Bitcoin. Proof of
 * work is checked separately: the RandomX hash of the header's "hashing blob" must be at or below
 * the target encoded in nBits.
 *
 * The hashing blob is laid out so that stock XMRig can mine it: XMRig writes its 4-byte nonce at
 * byte 39 of whatever blob a pool sends.
 *
 *   offset  size  field
 *        0     7  "DBNCPOW" (ASCII)
 *        7    32  hashPrevBlock  (raw bytes, as serialized in the header)
 *       39     4  nNonce         (little endian)
 *       43    32  hashMerkleRoot (raw bytes)
 *       75     4  nTime          (little endian)
 *       79     4  nBits          (little endian)
 *       83     4  nVersion       (little endian)
 *
 * The RandomX key ("seed hash" in XMRig) changes every RANDOMX_EPOCH_SECONDS of block time:
 *   key = SHA256("Dabn Coin DBNC RandomX epoch " + decimal(nTime / RANDOMX_EPOCH_SECONDS))
 * Because the key depends only on the header's own timestamp, any header's proof of work can be
 * checked on its own, without knowing the rest of the chain.
 */
namespace dbnc {

inline constexpr size_t POW_BLOB_SIZE{87};
inline constexpr size_t POW_BLOB_NONCE_OFFSET{39};
inline constexpr int64_t RANDOMX_EPOCH_SECONDS{7 * 24 * 60 * 60};

using PoWBlob = std::array<unsigned char, POW_BLOB_SIZE>;

/** Build the RandomX input for a block header. */
PoWBlob GetPoWBlob(const CBlockHeader& header);

/** RandomX key epoch for a block timestamp. */
uint32_t GetRandomXEpoch(uint32_t time);

/** RandomX key for an epoch. The 32 raw bytes are what XMRig calls the "seed_hash". */
uint256 GetRandomXKey(uint32_t epoch);

/** RandomX key for a block timestamp. */
uint256 GetRandomXKeyForTime(uint32_t time);

/** RandomX hash of arbitrary input under a key (light mode, thread safe). */
uint256 RandomXHash(const uint256& key, std::span<const unsigned char> input);

/**
 * The proof-of-work hash of a block header. With use_cache, results are remembered by block hash,
 * because the same header is checked several times (headers message, block, compact block).
 * Mining loops that try many nonces should pass use_cache = false.
 */
uint256 GetPoWHash(const CBlockHeader& header, bool use_cache = true);

} // namespace dbnc

#endif // BITCOIN_POW_RANDOMX_H
