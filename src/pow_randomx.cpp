// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <pow_randomx.h>

#include <crypto/common.h>
#include <crypto/sha256.h>
#include <primitives/block.h>
#include <sync.h>

#include <randomx.h>

#if defined(__APPLE__)
#include <TargetConditionals.h>
#endif

#include <cstring>
#include <deque>
#include <memory>
#include <new>
#include <string>
#include <unordered_map>

namespace dbnc {
namespace {

constexpr char POW_BLOB_TAG[]{"DBNCPOW"};
static_assert(sizeof(POW_BLOB_TAG) - 1 + 32 == POW_BLOB_NONCE_OFFSET);

//! RandomX light-mode contexts kept in memory (about 256 MiB each). Two cover an epoch change.
constexpr size_t MAX_CONTEXTS{2};
//! Proof-of-work hashes remembered by block hash.
constexpr size_t MAX_CACHED_POW_HASHES{50'000};

struct RandomXContext {
    uint256 key;
    randomx_cache* cache{nullptr};
    randomx_vm* vm{nullptr};

    RandomXContext() = default;
    RandomXContext(const RandomXContext&) = delete;
    RandomXContext& operator=(const RandomXContext&) = delete;
    ~RandomXContext()
    {
        if (vm) randomx_destroy_vm(vm);
        if (cache) randomx_release_cache(cache);
    }
};

std::unique_ptr<RandomXContext> MakeContext(const uint256& key)
{
    // Prefer the JIT compiler (W^X), fall back to the interpreter if executable memory is refused.
#if defined(__APPLE__) && TARGET_OS_IPHONE
    // iPhone apps may not create executable memory, so the JIT can't run there: use the interpreter.
    const randomx_flags detected{randomx_flags(randomx_get_flags() & ~RANDOMX_FLAG_JIT)};
#else
    const randomx_flags detected{randomx_get_flags()};
#endif
    for (const randomx_flags flags : {randomx_flags(detected | RANDOMX_FLAG_SECURE),
                                      randomx_flags(detected & ~(RANDOMX_FLAG_JIT | RANDOMX_FLAG_SECURE))}) {
        auto ctx{std::make_unique<RandomXContext>()};
        ctx->key = key;
        ctx->cache = randomx_alloc_cache(flags);
        if (!ctx->cache) continue;
        randomx_init_cache(ctx->cache, key.data(), key.size());
        ctx->vm = randomx_create_vm(flags, ctx->cache, nullptr);
        if (!ctx->vm) continue;
        return ctx;
    }
    throw std::bad_alloc();
}

struct Uint256Hasher {
    size_t operator()(const uint256& h) const { return ReadLE64(h.data()); }
};

Mutex g_randomx_mutex;
//! Most recently used context last.
std::deque<std::unique_ptr<RandomXContext>> g_contexts GUARDED_BY(g_randomx_mutex);
std::unordered_map<uint256, uint256, Uint256Hasher> g_pow_hashes GUARDED_BY(g_randomx_mutex);
std::deque<uint256> g_pow_hash_order GUARDED_BY(g_randomx_mutex);

RandomXContext& GetContext(const uint256& key) EXCLUSIVE_LOCKS_REQUIRED(g_randomx_mutex)
{
    for (auto it{g_contexts.begin()}; it != g_contexts.end(); ++it) {
        if ((*it)->key == key) {
            auto ctx{std::move(*it)};
            g_contexts.erase(it);
            g_contexts.push_back(std::move(ctx));
            return *g_contexts.back();
        }
    }
    if (g_contexts.size() >= MAX_CONTEXTS) g_contexts.pop_front();
    g_contexts.push_back(MakeContext(key));
    return *g_contexts.back();
}

uint256 HashLocked(const uint256& key, std::span<const unsigned char> input) EXCLUSIVE_LOCKS_REQUIRED(g_randomx_mutex)
{
    RandomXContext& ctx{GetContext(key)};
    uint256 out;
    static_assert(RANDOMX_HASH_SIZE == uint256::size());
    randomx_calculate_hash(ctx.vm, input.data(), input.size(), out.data());
    return out;
}

} // namespace

PoWBlob GetPoWBlob(const CBlockHeader& header)
{
    PoWBlob blob;
    unsigned char* p{blob.data()};
    std::memcpy(p, POW_BLOB_TAG, 7);
    p += 7;
    std::memcpy(p, header.hashPrevBlock.data(), 32);
    p += 32;
    WriteLE32(p, header.nNonce);
    p += 4;
    std::memcpy(p, header.hashMerkleRoot.data(), 32);
    p += 32;
    WriteLE32(p, header.nTime);
    p += 4;
    WriteLE32(p, header.nBits);
    p += 4;
    WriteLE32(p, static_cast<uint32_t>(header.nVersion));
    return blob;
}

uint32_t GetRandomXEpoch(uint32_t time)
{
    return static_cast<uint32_t>(time / RANDOMX_EPOCH_SECONDS);
}

uint256 GetRandomXKey(uint32_t epoch)
{
    const std::string preimage{"Dabn Coin DBNC RandomX epoch " + std::to_string(epoch)};
    uint256 key;
    CSHA256().Write(reinterpret_cast<const unsigned char*>(preimage.data()), preimage.size()).Finalize(key.data());
    return key;
}

uint256 GetRandomXKeyForTime(uint32_t time)
{
    return GetRandomXKey(GetRandomXEpoch(time));
}

uint256 RandomXHash(const uint256& key, std::span<const unsigned char> input)
{
    LOCK(g_randomx_mutex);
    return HashLocked(key, input);
}

uint256 GetPoWHash(const CBlockHeader& header, bool use_cache)
{
    const PoWBlob blob{GetPoWBlob(header)};
    const uint256 key{GetRandomXKeyForTime(header.nTime)};
    if (!use_cache) return RandomXHash(key, blob);

    const uint256 block_hash{header.GetHash()};
    LOCK(g_randomx_mutex);
    if (const auto it{g_pow_hashes.find(block_hash)}; it != g_pow_hashes.end()) return it->second;

    const uint256 pow_hash{HashLocked(key, blob)};

    if (g_pow_hash_order.size() >= MAX_CACHED_POW_HASHES) {
        g_pow_hashes.erase(g_pow_hash_order.front());
        g_pow_hash_order.pop_front();
    }
    g_pow_hashes.emplace(block_hash, pow_hash);
    g_pow_hash_order.push_back(block_hash);
    return pow_hash;
}

} // namespace dbnc
