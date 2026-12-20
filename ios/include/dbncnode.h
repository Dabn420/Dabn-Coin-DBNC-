// The Dabn Coin node, linked into DBNC Wallet for iPhone (ios/build-node.sh).
#ifndef DBNC_NODE_H
#define DBNC_NODE_H

#ifdef __cplusplus
extern "C" {
#endif

/// Runs the node with dabncoind's command-line arguments (argv[0] is the program name) until it
/// is told to stop over RPC. Call it once per app launch, on a thread of its own with a large
/// stack. Returns the node's exit status.
int dbnc_ios_node_main(int argc, char** argv);

#ifdef __cplusplus
}
#endif

#endif
