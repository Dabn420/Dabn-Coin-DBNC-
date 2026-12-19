// Copyright (c) 2025-present The Bitcoin Core developers
// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

// Dabn Coin: Bitcoin Core runs this test on testnet4 (testnet4_miner_tests). DBNC has no
// testnet4 (its Bitcoin genesis block has no RandomX proof of work) and DBNC's testnet does not
// allow minimum-difficulty blocks, so regtest is the DBNC chain where waitNext() hands out a new
// template once the tip is 20 minutes old. The test checks that rule there.

#include <chain.h>
#include <interfaces/mining.h>
#include <node/mining_types.h>
#include <primitives/block.h>
#include <sync.h>
#include <test/util/common.h>
#include <test/util/setup_common.h>
#include <test/util/time.h>
#include <util/time.h>
#include <validation.h>

#include <boost/test/unit_test.hpp>

#include <memory>

using interfaces::BlockTemplate;
using interfaces::Mining;
using node::BlockWaitOptions;

namespace regtest_miner_tests {

struct RegtestMinerTestingSetup : public TestingSetup {
    RegtestMinerTestingSetup() : TestingSetup{ChainType::REGTEST} {}
    std::unique_ptr<Mining> MakeMining()
    {
        return interfaces::MakeMining(m_node, /*wait_loaded=*/false);
    }
};
} // namespace regtest_miner_tests

BOOST_FIXTURE_TEST_SUITE(regtest_miner_tests, RegtestMinerTestingSetup)

BOOST_AUTO_TEST_CASE(MiningInterface)
{
    BOOST_REQUIRE(m_node.chainman->GetConsensus().fPowAllowMinDifficultyBlocks);

    auto mining{MakeMining()};
    BOOST_REQUIRE(mining);

    std::unique_ptr<BlockTemplate> block_template;

    // Set node time a few minutes past the regtest genesis block
    const auto template_time{3min + WITH_LOCK(cs_main, return m_node.chainman->ActiveChain().Tip()->Time())};
    FakeNodeClock clock{template_time};

    block_template = mining->createNewBlock({}, /*cooldown=*/false);
    BOOST_REQUIRE(block_template);

    // The template should use the mocked system time
    BOOST_REQUIRE_EQUAL(block_template->getBlockHeader().Time(), template_time);

    const BlockWaitOptions wait_options{.timeout = MillisecondsDouble{0}, .fee_threshold = 1};

    // waitNext() should return nullptr because there is no better template
    auto should_be_nullptr = block_template->waitNext(wait_options);
    BOOST_REQUIRE(should_be_nullptr == nullptr);

    // This remains the case when exactly 20 minutes have gone by
    clock += 17min;
    should_be_nullptr = block_template->waitNext(wait_options);
    BOOST_REQUIRE(should_be_nullptr == nullptr);

    // One second later a minimum difficulty block is allowed and it returns a new template.
    // Note that we can't test the difficulty itself: regtest does not retarget and is
    // always at its minimum difficulty.
    clock += 1s;
    block_template = block_template->waitNext(wait_options);
    BOOST_REQUIRE(block_template);
}

BOOST_AUTO_TEST_SUITE_END()
