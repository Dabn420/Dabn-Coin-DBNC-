// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

// The node for DBNC Wallet on iPhone. An iPhone app can't start another program, so the app links
// the node as a library (dabncoin_ios) and runs it on a thread of its own: bitcoind.cpp's main(),
// renamed dbnc_node_main, called with the same arguments dabncoind would get.

#define main dbnc_node_main
#include <bitcoind.cpp>
#undef main

extern "C" int dbnc_ios_node_main(int argc, char** argv)
{
    return dbnc_node_main(argc, argv);
}
