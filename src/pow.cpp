// Copyright (c) 2009-2010 Satoshi Nakamoto
// Copyright (c) 2009-present The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include <pow.h>

#include <arith_uint256.h>
#include <chain.h>
#include <pow_randomx.h>
#include <primitives/block.h>
#include <uint256.h>
#include <util/check.h>

#include <algorithm>

unsigned int GetNextWorkRequired(const CBlockIndex* pindexLast, const CBlockHeader *pblock, const Consensus::Params& params)
{
    assert(pindexLast != nullptr);
    if (params.fPowNoRetargeting) return pindexLast->nBits;
    return GetNextWorkRequiredLWMA(pindexLast, params);
}

// LWMA-1 by zawy12 (https://github.com/zawy12/difficulty-algorithms/issues/3), adapted for
// Dabn Coin. While the chain is shorter than the averaging window, every block mined so far is
// used, so difficulty starts adjusting from block 2 instead of staying at the minimum.
unsigned int GetNextWorkRequiredLWMA(const CBlockIndex* pindexLast, const Consensus::Params& params)
{
    assert(pindexLast != nullptr);
    const arith_uint256 pow_limit{UintToArith256(params.powLimit)};
    const int64_t T{params.nPowTargetSpacing};
    const int64_t height{pindexLast->nHeight};
    const int64_t N{std::min<int64_t>(params.nLwmaAveragingWindow, height)};
    if (N < 1) return pow_limit.GetCompact();

    // k makes the weighted solve-time sum equal the average target when blocks arrive every T.
    const int64_t k{N * (N + 1) * T / 2};

    arith_uint256 sum_target;
    int64_t weighted_solvetimes{0};
    int64_t previous_timestamp{pindexLast->GetAncestor(height - N)->GetBlockTime()};
    for (int64_t i{height - N + 1}, j{1}; i <= height; ++i, ++j) {
        const CBlockIndex* block{pindexLast->GetAncestor(i)};
        // Out-of-order timestamps are treated as 1 second solves, and one slow block can count
        // for at most 6 target spacings, so timestamp games can't swing difficulty much.
        const int64_t this_timestamp{std::max(block->GetBlockTime(), previous_timestamp + 1)};
        const int64_t solvetime{std::min(6 * T, this_timestamp - previous_timestamp)};
        previous_timestamp = this_timestamp;
        weighted_solvetimes += solvetime * j;

        arith_uint256 target;
        target.SetCompact(block->nBits);
        sum_target += target / arith_uint256{static_cast<uint64_t>(k * N)};
    }

    arith_uint256 next_target{sum_target * arith_uint256{static_cast<uint64_t>(weighted_solvetimes)}};
    if (next_target > pow_limit || next_target == 0) next_target = pow_limit;
    return next_target.GetCompact();
}

unsigned int CalculateNextWorkRequired(const CBlockIndex* pindexLast, int64_t nFirstBlockTime, const Consensus::Params& params)
{
    if (params.fPowNoRetargeting)
        return pindexLast->nBits;

    // Limit adjustment step
    int64_t nActualTimespan = pindexLast->GetBlockTime() - nFirstBlockTime;
    if (nActualTimespan < params.nPowTargetTimespan/4)
        nActualTimespan = params.nPowTargetTimespan/4;
    if (nActualTimespan > params.nPowTargetTimespan*4)
        nActualTimespan = params.nPowTargetTimespan*4;

    // Retarget
    const arith_uint256 bnPowLimit = UintToArith256(params.powLimit);
    arith_uint256 bnNew;

    // Special difficulty rule for Testnet4
    if (params.enforce_BIP94) {
        // Here we use the first block of the difficulty period. This way
        // the real difficulty is always preserved in the first block as
        // it is not allowed to use the min-difficulty exception.
        int nHeightFirst = pindexLast->nHeight - (params.DifficultyAdjustmentInterval()-1);
        const CBlockIndex* pindexFirst = pindexLast->GetAncestor(nHeightFirst);
        bnNew.SetCompact(pindexFirst->nBits);
    } else {
        bnNew.SetCompact(pindexLast->nBits);
    }

    bnNew *= nActualTimespan;
    bnNew /= params.nPowTargetTimespan;

    if (bnNew > bnPowLimit)
        bnNew = bnPowLimit;

    return bnNew.GetCompact();
}

// Check that on difficulty adjustments, the new difficulty does not increase
// or decrease beyond the permitted limits.
bool PermittedDifficultyTransition(const Consensus::Params& params, int64_t height, uint32_t old_nbits, uint32_t new_nbits)
{
    if (params.fPowAllowMinDifficultyBlocks) return true;
    // See pow.h: with per-block LWMA retargeting only the target's validity can be checked here.
    return DeriveTarget(new_nbits, params.powLimit).has_value();
}

// Bypasses the actual proof of work check during fuzz testing with a simplified validation checking whether
// the most significant bit of the last byte of the block hash is set.
bool CheckProofOfWork(const CBlockHeader& header, const Consensus::Params& params, bool use_cache)
{
    if (EnableFuzzDeterminism()) return (header.GetHash().data()[31] & 0x80) == 0;
    // Reject an invalid nBits before spending CPU time on RandomX.
    if (!DeriveTarget(header.nBits, params.powLimit)) return false;
    return CheckProofOfWorkImpl(dbnc::GetPoWHash(header, use_cache), header.nBits, params);
}

std::optional<arith_uint256> DeriveTarget(unsigned int nBits, const uint256 pow_limit)
{
    bool fNegative;
    bool fOverflow;
    arith_uint256 bnTarget;

    bnTarget.SetCompact(nBits, &fNegative, &fOverflow);

    // Check range
    if (fNegative || bnTarget == 0 || fOverflow || bnTarget > UintToArith256(pow_limit))
        return {};

    return bnTarget;
}

bool CheckProofOfWorkImpl(uint256 pow_hash, unsigned int nBits, const Consensus::Params& params)
{
    auto bnTarget{DeriveTarget(nBits, params.powLimit)};
    if (!bnTarget) return false;

    // Check proof of work matches claimed amount
    if (UintToArith256(pow_hash) > bnTarget)
        return false;

    return true;
}
