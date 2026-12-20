import XCTest
@testable import DBNCWallet

/// The whole wallet on the iPhone simulator: the app's built-in DBNC node runs on a private test
/// network (regtest), the wallet is created from 12 words the same way the app does it, then
/// coins are mined, a payment is sent, and it lands in a block.
final class NodeFlowTests: XCTestCase {
    static let words = Array(repeating: "abandon", count: 11) + ["about"]

    override class func setUp() {
        super.setUp()
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("dbnc-regtest-\(UUID().uuidString)")
        Node.shared.start(network: .regtest, rpcPort: 24398, dataDir: dir)
    }

    func testWalletFlow() async throws {
        let node = Node.shared
        let started = Date()
        try await node.waitReady(timeout: 180)
        print("DBNC test: node ready after \(Int(Date().timeIntervalSince(started))) s")

        // Same wallet as the app makes: blank, encrypted, the phrase's two descriptors.
        try await node.createWallet(words: Self.words, restoring: false)
        XCTAssertTrue(Vault.hasWallet)
        XCTAssertEqual(try Vault.phrase(), Self.words.joined(separator: " "))
        let info = try await node.wallet("getwalletinfo") as? [String: Any]
        XCTAssertNotNil(info?["unlocked_until"], "the wallet is encrypted")
        XCTAssertEqual(info?["unlocked_until"] as? Int, 0, "and locked again")

        // The first receiving address is the one the DBNC node on a PC derives from these words.
        let first = try await node.receiveAddress(forceNew: false)
        XCTAssertEqual(first, "rdbnc1qqcjqgyqs2tlwlm3zrshdr42lkhdxwlqhz7wsw7")
        let again = try await node.receiveAddress(forceNew: false)
        XCTAssertEqual(again, first, "an unpaid address is shown again")

        // Mine 101 blocks to it (RandomX with the interpreter, as on an iPhone).
        let t0 = Date()
        _ = try await node.rpc("generatetoaddress", [101, first], timeout: 1800)
        print("DBNC test: mined 101 blocks in \(Int(Date().timeIntervalSince(t0))) s")
        let balances = try await node.wallet("getbalances") as? [String: Any]
        let trusted = Amount.sats((balances?["mine"] as? [String: Any])?["trusted"])
        XCTAssertGreaterThan(trusted, 0)

        let paid = try await node.receiveAddress(forceNew: false)
        XCTAssertNotEqual(paid, first, "a fresh address once the last one was paid")

        // Send 1 DBNC the way the Send screen does: fee preview, then the payment.
        let to = try await node.wallet("getnewaddress", ["label": "", "address_type": "bech32"]) as? String ?? ""
        let fee = try await node.previewFee(to: to, sats: 100_000_000, sendAll: false)
        XCTAssertGreaterThan(fee, 0)
        XCTAssertLessThan(fee, 10_000)
        let txid = try await node.send(to: to, sats: 100_000_000, sendAll: false)
        XCTAssertEqual(txid.count, 64)
        let locked = try await node.wallet("getwalletinfo") as? [String: Any]
        XCTAssertEqual(locked?["unlocked_until"] as? Int, 0, "locked again after sending")

        _ = try await node.rpc("generatetoaddress", [1, first], timeout: 600)
        let txs = try await node.wallet("listtransactions", ["*", 100]) as? [[String: Any]] ?? []
        let activity = Activity.group(txs)
        let moved = try XCTUnwrap(activity.first { $0.txid == txid })
        XCTAssertTrue(moved.sent && moved.received)
        XCTAssertEqual(moved.confirmations, 1)
        XCTAssertEqual(moved.title, "Moved within your wallet")
        XCTAssertTrue(activity.contains { $0.kind != nil }, "mined coins are listed")

        // "All" sends everything, fee taken out of the amount.
        let bal2 = try await node.wallet("getbalances") as? [String: Any]
        let all = Amount.sats((bal2?["mine"] as? [String: Any])?["trusted"])
        let feeAll = try await node.previewFee(to: to, sats: all, sendAll: true)
        XCTAssertGreaterThan(feeAll, 0)
        print("DBNC test: whole flow took \(Int(Date().timeIntervalSince(started))) s")
    }
}
