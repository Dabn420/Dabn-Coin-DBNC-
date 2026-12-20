// Copyright (c) 2026 The Dabn Coin developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

// Links the iPhone node library (dabncoin_ios) into a program to check that it is complete.
extern "C" int dbnc_ios_node_main(int argc, char** argv);

int main(int argc, char** argv)
{
    return dbnc_ios_node_main(argc, argv);
}
