import SwiftUI

/// One line of activity: a transaction, with its parts added together.
struct Activity: Identifiable, Hashable {
    var txid: String
    var kind: String?          // generate, immature, orphan (mined coins)
    var address: String?
    var amount: Int64 = 0
    var fee: Int64 = 0
    var time: Int = 0
    var confirmations: Int = 0
    var sent = false
    var received = false
    var id: String { txid }

    var title: String {
        if let kind { return kind == "orphan" ? "Mined (not in the chain)" : "Mined" }
        if sent && received { return "Moved within your wallet" }
        if sent { return "Sent to " + (Contacts.name(for: address) ?? shortAddress(address)) }
        return "Received"
    }

    /// The amount shown: what came in (+) or went out (−), fee included for payments sent.
    var shown: Int64 {
        if kind != nil { return amount }
        if sent && received { return fee }
        if sent { return amount + fee }
        return amount
    }

    var color: Color {
        if let kind { return kind == "orphan" ? Theme.muted : Theme.good }
        if sent { return Theme.bright }
        return Theme.good
    }

    var when: String {
        if confirmations <= 0 { return "Waiting for a block" }
        let date = Date(timeIntervalSince1970: TimeInterval(time)).formatted(date: .abbreviated, time: .shortened)
        if kind == "immature" { return "\(date) · usable in \(max(1, 100 - confirmations)) blocks" }
        return confirmations < 6 ? "\(date) · \(confirmations) confirmation\(confirmations == 1 ? "" : "s")" : date
    }

    static func group(_ txs: [[String: Any]]) -> [Activity] {
        var order: [String] = []
        var byTx: [String: Activity] = [:]
        for e in txs {
            guard let txid = e["txid"] as? String else { continue }
            var a = byTx[txid] ?? Activity(txid: txid, time: (e["time"] as? Int) ?? 0, confirmations: (e["confirmations"] as? Int) ?? 0)
            if byTx[txid] == nil { order.append(txid) }
            let amt = Amount.sats(e["amount"])
            switch (e["category"] as? String) ?? "" {
            case "send":
                a.sent = true
                a.amount += amt
                a.fee = Amount.sats(e["fee"])
                if a.address == nil { a.address = e["address"] as? String }
            case "receive":
                a.received = true
                a.amount += amt
                if !a.sent { a.address = e["address"] as? String }
            case let cat:
                a.kind = cat
                a.amount += amt
                a.address = e["address"] as? String
            }
            byTx[txid] = a
        }
        return order.reversed().compactMap { byTx[$0] }
    }
}

enum Route: Hashable {
    case receive
    case send(address: String?, amount: String?)
    case sent(txid: String, address: String, sats: Int64)
    case contacts
    case settings
    case activity(Activity)
    case phrase
}

struct Approval: Identifiable {
    let id = UUID()
    let reason: String
    let done: (Bool) -> Void
}

@MainActor
final class WalletModel: ObservableObject {
    enum Stage: Equatable {
        case welcome
        case showPhrase([String])
        case quiz([String])
        case restore
        case newPin([String], restoring: Bool)
        case creating([String], restoring: Bool)
        case locked
        case home
    }

    @Published var stage: Stage
    @Published var path: [Route] = []
    @Published var approval: Approval?

    // Node and wallet, refreshed every few seconds.
    @Published var syncText = "Starting the wallet's node…"
    @Published var upToDate = false
    @Published var hint: String?
    @Published var trusted: Int64 = -1
    @Published var notes: [String] = []
    @Published var history: [Activity] = []
    @Published var blocks = 0
    @Published var peers = -1

    // Setting up the wallet.
    @Published var createStatus = ""
    @Published var createProblem: String?

    private var pollTask: Task<Void, Never>?
    private var noPeersSince: Date?
    private var leftAt: Date?

    init() {
        stage = Vault.hasWallet ? (Pin.isSet ? .locked : .home) : .welcome
    }

    // MARK: - lifecycle

    func startPolling() {
        guard pollTask == nil else { return }
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.poll()
                try? await Task.sleep(nanoseconds: 3_000_000_000)
            }
        }
    }

    func backgrounded() {
        leftAt = Date()
    }

    /// Asks for the PIN again after a minute away.
    func foregrounded() {
        if let t = leftAt, Date().timeIntervalSince(t) > 60, stage == .home, Pin.isSet {
            approval = nil
            stage = .locked
        }
        leftAt = nil
    }

    // MARK: - reading the node

    func poll() async {
        let node = Node.shared
        do {
            let chain = try await node.rpc("getblockchaininfo") as? [String: Any] ?? [:]
            let count = try await node.rpc("getconnectioncount") as? Int ?? 0
            var balances: [String: Any]?
            var txs: [[String: Any]]?
            if Vault.hasWallet && (stage == .home || stage == .locked) {
                do {
                    balances = try await node.wallet("getbalances") as? [String: Any]
                } catch let e as Node.RpcError where e.code == -18 {
                    try await node.ensureLoaded()
                    balances = try await node.wallet("getbalances") as? [String: Any]
                }
                txs = try await node.wallet("listtransactions", ["*", 100]) as? [[String: Any]]
            }
            update(chain: chain, peers: count, balances: balances, txs: txs)
        } catch {
            update(problem: error.localizedDescription)
        }
    }

    private func update(chain: [String: Any], peers: Int, balances: [String: Any]?, txs: [[String: Any]]?) {
        let b = (chain["blocks"] as? Int) ?? 0, h = (chain["headers"] as? Int) ?? 0
        blocks = b
        self.peers = peers
        if peers <= 0 {
            syncText = "Looking for the DBNC network… (block \(b))"
        } else if h > b || ((chain["initialblockdownload"] as? Bool) == true && h == 0) {
            syncText = "Catching up: block \(b) of \(h)"
        } else {
            syncText = "Up to date · block \(b) · \(peers) connection\(peers == 1 ? "" : "s")"
        }
        upToDate = syncText.hasPrefix("Up to date")
        if peers <= 0 {
            if noPeersSince == nil { noPeersSince = Date() }
        } else {
            noPeersSince = nil
        }
        if let since = noPeersSince, Date().timeIntervalSince(since) > 45 {
            hint = "Can't reach the network yet. At home on the same Wi-Fi as a DBNC Node phone? Add that phone's address under Settings → Extra nodes."
        } else {
            hint = nil
        }
        if let mine = balances?["mine"] as? [String: Any] {
            trusted = Amount.sats(mine["trusted"])
            let pending = Amount.sats(mine["untrusted_pending"]), immature = Amount.sats(mine["immature"])
            var n: [String] = []
            if pending > 0 { n.append("+\(Amount.string(pending)) DBNC arriving (waiting for a block)") }
            if immature > 0 { n.append("\(Amount.string(immature)) DBNC from mining, usable after 100 blocks") }
            notes = n
        }
        if let txs { history = Activity.group(txs) }
    }

    private func update(problem: String) {
        upToDate = false
        if let status = Node.shared.exitStatus {
            syncText = "The wallet's node stopped (\(status)). Close the app completely and open it again."
        } else {
            syncText = problem.contains("starting") ? "Starting the wallet's node…" : problem
        }
    }

    // MARK: - setting up

    func create(_ words: [String], restoring: Bool) {
        stage = .creating(words, restoring: restoring)
        createProblem = nil
        createStatus = restoring
            ? "Starting the wallet's node, then looking through the whole DBNC chain for your coins. This can take a while the first time."
            : "Starting the wallet's node. This takes up to a minute the first time."
        Task {
            do {
                try await Node.shared.createWallet(words: words, restoring: restoring)
                path = []
                stage = .home
                await poll()
            } catch {
                createProblem = "The wallet couldn't be set up: \(error.localizedDescription)"
            }
        }
    }

    // MARK: - approving

    /// Face ID if it's on, otherwise the PIN; then the step runs.
    func approve(_ reason: String, then step: @escaping () -> Void) {
        let askPin = { [weak self] in
            self?.approval = Approval(reason: reason) { ok in if ok { step() } }
        }
        guard Pin.biometrics else { askPin(); return }
        Task {
            if await Pin.askBiometrics(reason: reason) { step() } else { askPin() }
        }
    }
}

/// Friendlier words for the node's error messages.
func friendly(_ error: Error) -> String {
    let m = error.localizedDescription
    if m.contains("Insufficient funds") { return "Not enough DBNC for this payment and its network fee." }
    if m.contains("starting") || m.contains("Loading") || m.contains("Verifying") { return "The wallet's node is still starting. Try again in a moment." }
    return m
}
