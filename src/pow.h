// Copyright (c) 2009-2010 Satoshi Nakamoto
// Copyright (c) 2009-present The Bitcoin Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef BITCOIN_POW_H
#define BITCOIN_POW_H

#include <consensus/params.h>

#include <cstdint>

class CBlockHeader;
class CBlockIndex;
class uint256;
class arith_uint256;

/**
 * Convert nBits value to target.
 *
 * @param[in] nBits     compact representation of the target
 * @param[in] pow_limit PoW limit (consensus parameter)
 *
 * @return              the proof-of-work target or nullopt if the nBits value
 *                      is invalid (due to overflow or exceeding pow_limit)
 */
std::optional<arith_uint256> DeriveTarget(unsigned int nBits, uint256 pow_limit);

unsigned int GetNextWorkRequired(const CBlockIndex* pindexLast, const CBlockHeader *pblock, const Consensus::Params&);
unsigned int CalculateNextWorkRequired(const CBlockIndex* pindexLast, int64_t nFirstBlockTime, const Consensus::Params&);

/**
 * Check a block header's proof of work: its RandomX hash (see pow_randomx.h) must be at or below
 * the target in nBits, and nBits must be valid for the chain.
 */
bool CheckProofOfWork(const CBlockHeader& header, const Consensus::Params&, bool use_cache = true);
/** Check that an already computed proof-of-work hash satisfies the target in nBits. */
bool CheckProofOfWorkImpl(uint256 pow_hash, unsigned int nBits, const Consensus::Params&);

/**
 * LWMA-1 difficulty adjustment (linearly weighted moving average of the last
 * nLwmaAveragingWindow solve times, by zawy12). Retargets every block.
 */
unsigned int GetNextWorkRequiredLWMA(const CBlockIndex* pindexLast, const Consensus::Params&);

/**
 * Return false if the proof-of-work requirement specified by new_nbits at a
 * given height is not possible, given the proof-of-work on the prior block as
 * specified by old_nbits.
 *
 * Dabn Coin retargets every block (LWMA), so neighbouring headers alone don't
 * bound the change. This only rejects targets that are invalid or easier than
 * powLimit; the exact rule is enforced when the header is connected.
 */
bool PermittedDifficultyTransition(const Consensus::Params& params, int64_t height, uint32_t old_nbits, uint32_t new_nbits);

#endif // BITCOIN_POW_H
