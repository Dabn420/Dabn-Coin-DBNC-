// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or https://opensource.org/license/mit/.

// Tests for the rules that make Dabn Coin (DBNC) different from Bitcoin: the supply schedule,
// the genesis blocks, RandomX proof of work and LWMA difficulty.

#include <addresstype.h>
#include <arith_uint256.h>
#include <chain.h>
#include <chainparams.h>
#include <chainparamsbase.h>
#include <consensus/amount.h>
#include <crypto/sha256.h>
#include <key_io.h>
#include <pow.h>
#include <pow_randomx.h>
#include <primitives/block.h>
#include <script/script.h>
#include <test/util/common.h>
#include <test/util/setup_common.h>
#include <uint256.h>
#include <validation.h>

#include <boost/test/unit_test.hpp>

#include <algorithm>
#include <cstdint>
#include <functional>
#include <limits>
#include <span>
#include <string>
#include <vector>

BOOST_FIXTURE_TEST_SUITE(dbnc_tests, BasicTestingSetup)

static constexpr CAmount BLOCK_REWARD{420'000'000}; // 4.2 DBNC
static constexpr int REWARD_END_HEIGHT{100'100'000};

static void CheckSupplySchedule(const Consensus::Params& params)
{
    BOOST_CHECK_EQUAL(params.nPowTargetSpacing, 2 * 60);
    BOOST_CHECK_EQUAL(params.nInitialSubsidy, BLOCK_REWARD);
    BOOST_CHECK_EQUAL(params.nSubsidyEndHeight, REWARD_END_HEIGHT);

    // 4.2 DBNC for every block, with no halvings, until the reward ends.
    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, params), BLOCK_REWARD);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(1, params), BLOCK_REWARD);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(525'600, params), BLOCK_REWARD);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(50'050'000, params), BLOCK_REWARD);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(REWARD_END_HEIGHT - 1, params), BLOCK_REWARD);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(REWARD_END_HEIGHT, params), 0);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(REWARD_END_HEIGHT + 1, params), 0);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(std::numeric_limits<int>::max(), params), 0);

    // Every coin that can ever be mined, genesis included: exactly 420,420,000 DBNC.
    CAmount total{0};
    for (int height{0}; height < REWARD_END_HEIGHT + 1'001'000; height += 1'001) {
        total += GetBlockSubsidy(height, params) * 1'001;
    }
    BOOST_CHECK_EQUAL(total, CAmount{420'420'000} * COIN);
    BOOST_CHECK_EQUAL(total, MAX_MONEY);
}

BOOST_AUTO_TEST_CASE(supply_schedule)
{
    CheckSupplySchedule(CreateChainParams(*m_node.args, ChainType::MAIN)->GetConsensus());
    CheckSupplySchedule(CreateChainParams(*m_node.args, ChainType::TESTNET)->GetConsensus());

    BOOST_CHECK_EQUAL(MAX_MONEY, CAmount{420'420'000} * COIN);
    BOOST_CHECK(MoneyRange(MAX_MONEY));
    BOOST_CHECK(!MoneyRange(MAX_MONEY + 1));

    // Regtest keeps Bitcoin's 50 DBNC halving every 150 blocks, which the inherited tests expect.
    const auto regtest{CreateChainParams(*m_node.args, ChainType::REGTEST)->GetConsensus()};
    BOOST_CHECK_EQUAL(GetBlockSubsidy(0, regtest), 50 * COIN);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(150, regtest), 25 * COIN);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(64 * 150, regtest), 0);
}

static void CheckGenesis(const ArgsManager& args, ChainType chain, const uint256& expected_hash, CAmount reward)
{
    const auto chainparams{CreateChainParams(args, chain)};
    const CBlock& genesis{chainparams->GenesisBlock()};
    BOOST_CHECK_EQUAL(genesis.GetHash(), expected_hash);
    BOOST_CHECK_EQUAL(chainparams->GetConsensus().hashGenesisBlock, expected_hash);
    BOOST_CHECK_EQUAL(genesis.nTime, 1797638400U); // 2026-12-19 00:00:00 UTC
    BOOST_REQUIRE_EQUAL(genesis.vtx.size(), 1U);
    BOOST_REQUIRE_EQUAL(genesis.vtx[0]->vout.size(), 1U);
    BOOST_CHECK_EQUAL(genesis.vtx[0]->vout[0].nValue, reward);
    // The genesis reward goes to OP_RETURN, so nobody holds a premine.
    BOOST_CHECK(genesis.vtx[0]->vout[0].scriptPubKey.IsUnspendable());
    BOOST_CHECK(CheckProofOfWork(genesis, chainparams->GetConsensus(), /*use_cache=*/false));
}

BOOST_AUTO_TEST_CASE(genesis_blocks)
{
    CheckGenesis(*m_node.args, ChainType::MAIN, uint256{"8949d8010f20ad173e9dd0d6b1f3e88ba80a048395af68cae9e35e43668e5145"}, BLOCK_REWARD);
    CheckGenesis(*m_node.args, ChainType::TESTNET, uint256{"c12381c8c264e89731eab5d24c87a0236b20b28bd8c7b9ee1fda5771788f2a4c"}, BLOCK_REWARD);
    CheckGenesis(*m_node.args, ChainType::REGTEST, uint256{"bb2b4211409596674dd9c4ebda3b01bca58b30f0bca18bdff4e5ec76e215662b"}, 50 * COIN);
}

BOOST_AUTO_TEST_CASE(network_identity)
{
    const auto main{CreateChainParams(*m_node.args, ChainType::MAIN)};
    const auto test{CreateChainParams(*m_node.args, ChainType::TESTNET)};
    const auto regtest{CreateChainParams(*m_node.args, ChainType::REGTEST)};
    BOOST_CHECK_EQUAL(main->GetDefaultPort(), 24200);
    BOOST_CHECK_EQUAL(test->GetDefaultPort(), 34200);
    BOOST_CHECK_EQUAL(regtest->GetDefaultPort(), 44200);
    BOOST_CHECK_EQUAL(CreateBaseChainParams(ChainType::MAIN)->RPCPort(), 24199);
    BOOST_CHECK_EQUAL(CreateBaseChainParams(ChainType::TESTNET)->RPCPort(), 34199);
    BOOST_CHECK_EQUAL(CreateBaseChainParams(ChainType::REGTEST)->RPCPort(), 44199);

    const MessageStartChars main_magic{0xdb, 0xe5, 0xc0, 0xb4};
    BOOST_CHECK(main->MessageStart() == main_magic);
    BOOST_CHECK(main->MessageStart() != test->MessageStart());
    BOOST_CHECK(main->MessageStart() != regtest->MessageStart());

    BOOST_CHECK_EQUAL(main->Bech32HRP(), "dbnc");
    BOOST_CHECK_EQUAL(test->Bech32HRP(), "tdbnc");
    BOOST_CHECK_EQUAL(regtest->Bech32HRP(), "rdbnc");

    // This fixture selects the main network, so addresses use its prefixes.
    BOOST_CHECK_EQUAL(EncodeDestination(WitnessV0KeyHash{uint160{}}).substr(0, 6), "dbnc1q");
    BOOST_CHECK_EQUAL(EncodeDestination(PKHash{uint160{}}).substr(0, 1), "d");
    BOOST_CHECK_EQUAL(EncodeDestination(ScriptHash{uint160{}}).substr(0, 1), "b");
}

BOOST_AUTO_TEST_CASE(pow_blob_layout)
{
    CBlockHeader header;
    header.nVersion = 0x20000004;
    header.hashPrevBlock = uint256{"00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"};
    header.hashMerkleRoot = uint256{"ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100"};
    header.nTime = 1797638400;
    header.nBits = 0x1e0fffff;
    header.nNonce = 0xdeadbeef;

    const dbnc::PoWBlob blob{dbnc::GetPoWBlob(header)};
    BOOST_REQUIRE_EQUAL(blob.size(), 87U);
    const std::string tag{"DBNCPOW"};
    BOOST_CHECK(std::equal(tag.begin(), tag.end(), blob.begin()));
    BOOST_CHECK(std::equal(header.hashPrevBlock.begin(), header.hashPrevBlock.end(), blob.begin() + 7));
    // XMRig writes its nonce at byte 39, little endian.
    BOOST_CHECK_EQUAL(dbnc::POW_BLOB_NONCE_OFFSET, 39U);
    BOOST_CHECK_EQUAL(blob[39], 0xef);
    BOOST_CHECK_EQUAL(blob[40], 0xbe);
    BOOST_CHECK_EQUAL(blob[41], 0xad);
    BOOST_CHECK_EQUAL(blob[42], 0xde);
    BOOST_CHECK(std::equal(header.hashMerkleRoot.begin(), header.hashMerkleRoot.end(), blob.begin() + 43));
    BOOST_CHECK_EQUAL(blob[75], 0x00); // nTime 0x6b25c900
    BOOST_CHECK_EQUAL(blob[78], 0x6b);
    BOOST_CHECK_EQUAL(blob[79], 0xff); // nBits 0x1e0fffff
    BOOST_CHECK_EQUAL(blob[82], 0x1e);
    BOOST_CHECK_EQUAL(blob[83], 0x04); // nVersion 0x20000004
    BOOST_CHECK_EQUAL(blob[86], 0x20);
}

BOOST_AUTO_TEST_CASE(randomx_key_epochs)
{
    BOOST_CHECK_EQUAL(dbnc::RANDOMX_EPOCH_SECONDS, 7 * 24 * 60 * 60);
    BOOST_CHECK_EQUAL(dbnc::GetRandomXEpoch(1797638400), 2972U);
    BOOST_CHECK_EQUAL(dbnc::GetRandomXEpoch(2972 * 604800 - 1), 2971U);
    BOOST_CHECK_EQUAL(dbnc::GetRandomXEpoch(2972 * 604800), 2972U);

    // key = SHA256("Dabn Coin DBNC RandomX epoch <n>")
    const std::string preimage{"Dabn Coin DBNC RandomX epoch 2972"};
    unsigned char expected[CSHA256::OUTPUT_SIZE];
    CSHA256().Write(reinterpret_cast<const unsigned char*>(preimage.data()), preimage.size()).Finalize(expected);
    const uint256 key{dbnc::GetRandomXKey(2972)};
    BOOST_CHECK(std::equal(key.begin(), key.end(), expected));
    // GetHex() shows the bytes reversed; the raw key (XMRig's seed_hash) is f6e622c8...f8fd353b.
    BOOST_CHECK_EQUAL(key.GetHex(), "3b35fdf8e32672702671cc86cd95003f0c237367a7f5e22aedc3cc21c822e6f6");
    BOOST_CHECK(dbnc::GetRandomXKeyForTime(1797638400) == key);
    BOOST_CHECK(dbnc::GetRandomXKeyForTime(1797638400 + 604800) != key);
}

BOOST_AUTO_TEST_CASE(randomx_proof_of_work)
{
    const auto chainparams{CreateChainParams(*m_node.args, ChainType::MAIN)};
    const auto& consensus{chainparams->GetConsensus()};
    CBlockHeader header{static_cast<const CBlockHeader&>(chainparams->GenesisBlock())};

    // Known answer, computed independently by mining/gateway/dbncpow.py.
    BOOST_CHECK_EQUAL(dbnc::GetPoWHash(header, /*use_cache=*/false),
                      uint256{"0000d5d9065893a2222033bb7a6d0b853d8a8416b030cf9b491b2a166538a45c"});
    BOOST_CHECK(CheckProofOfWork(header, consensus, /*use_cache=*/false));

    // The block ID is SHA256d; the proof of work is RandomX. They are different hashes.
    BOOST_CHECK(dbnc::GetPoWHash(header, /*use_cache=*/false) != header.GetHash());

    // Nonce 34243 does not meet the target.
    header.nNonce = 34243;
    BOOST_CHECK_EQUAL(dbnc::GetPoWHash(header, /*use_cache=*/false),
                      uint256{"8fc8051cd3873f9f28cc421c43f514bbe4fae5d9a74211c70e0d446319c85fff"});
    BOOST_CHECK(!CheckProofOfWork(header, consensus, /*use_cache=*/false));

    // A target easier than powLimit is refused before any hashing.
    header.nNonce = 34244;
    header.nBits = 0x2000ffff;
    BOOST_CHECK(!CheckProofOfWork(header, consensus, /*use_cache=*/false));
}

/** Build a chain of n blocks with the given nBits; solvetime(i) is the gap before block i. */
static void BuildChain(std::vector<CBlockIndex>& blocks, uint32_t nbits, const std::function<int64_t(int)>& solvetime)
{
    for (size_t i{0}; i < blocks.size(); ++i) {
        blocks[i].pprev = i ? &blocks[i - 1] : nullptr;
        blocks[i].nHeight = i;
        blocks[i].nTime = i ? blocks[i - 1].nTime + solvetime(i) : 1797638400;
        blocks[i].nBits = nbits;
        blocks[i].BuildSkip();
    }
}

static double TargetRatio(uint32_t new_bits, uint32_t old_bits)
{
    arith_uint256 a, b;
    a.SetCompact(new_bits);
    b.SetCompact(old_bits);
    return a.getdouble() / b.getdouble();
}

BOOST_AUTO_TEST_CASE(lwma_difficulty)
{
    const auto chainparams{CreateChainParams(*m_node.args, ChainType::MAIN)};
    const auto& params{chainparams->GetConsensus()};
    const int64_t T{params.nPowTargetSpacing};
    const uint32_t pow_limit_bits{UintToArith256(params.powLimit).GetCompact()};
    BOOST_CHECK_EQUAL(pow_limit_bits, 0x1f00ffffU);
    BOOST_CHECK_EQUAL(params.nLwmaAveragingWindow, 90);
    const uint32_t bits{0x1d7fffff}; // well below powLimit

    std::vector<CBlockIndex> blocks(300);

    // Blocks on time: difficulty stays put.
    BuildChain(blocks, bits, [&](int) { return T; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&blocks.back(), nullptr, params), bits), 1.0, 0.1);

    // Blocks twice as fast: the target halves (difficulty doubles).
    BuildChain(blocks, bits, [&](int) { return T / 2; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&blocks.back(), nullptr, params), bits), 0.5, 0.1);

    // Blocks twice as slow: the target doubles.
    BuildChain(blocks, bits, [&](int) { return 2 * T; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&blocks.back(), nullptr, params), bits), 2.0, 0.1);

    // One very slow last block counts as at most 6 target spacings:
    // weighted time = k + 5*T*N, so the target rises by 5*T*N/k = 10/91.
    BuildChain(blocks, bits, [&](int i) { return i == 299 ? 1000 * T : T; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&blocks.back(), nullptr, params), bits), 1.0 + 10.0 / 91.0, 0.1);

    // A last block stamped before its parent counts as a 1-second solve: the target drops by (T-1)*N/k.
    BuildChain(blocks, bits, [&](int i) { return i == 299 ? -1000 : T; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&blocks.back(), nullptr, params), bits),
                      1.0 - double(T - 1) * 90 / (90.0 * 91 * T / 2), 0.1);

    // The target never goes above powLimit.
    BuildChain(blocks, pow_limit_bits, [&](int) { return 4 * T; });
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&blocks.back(), nullptr, params), pow_limit_bits);

    // A young chain averages over the blocks it has: with fast blocks it gets harder at once.
    std::vector<CBlockIndex> young(6);
    BuildChain(young, pow_limit_bits, [&](int) { return T / 4; });
    BOOST_CHECK_CLOSE(TargetRatio(GetNextWorkRequired(&young.back(), nullptr, params), pow_limit_bits), 0.25, 0.5);
    std::vector<CBlockIndex> genesis_only(1);
    BuildChain(genesis_only, bits, [&](int) { return T; });
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&genesis_only.back(), nullptr, params), pow_limit_bits);

    // Every new target is accepted by the header checks.
    BOOST_CHECK(PermittedDifficultyTransition(params, 300, bits, GetNextWorkRequired(&blocks.back(), nullptr, params)));
    BOOST_CHECK(!PermittedDifficultyTransition(params, 300, bits, 0x2000ffff));
}

BOOST_AUTO_TEST_CASE(regtest_does_not_retarget)
{
    const auto chainparams{CreateChainParams(*m_node.args, ChainType::REGTEST)};
    const auto& params{chainparams->GetConsensus()};
    BOOST_CHECK(params.fPowNoRetargeting);
    std::vector<CBlockIndex> blocks(10);
    BuildChain(blocks, 0x207fffff, [](int) { return 1; });
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&blocks.back(), nullptr, params), 0x207fffffU);
}

BOOST_AUTO_TEST_SUITE_END()
