import Foundation

/// The wallet's own Dabn Coin node: the same program as DBNC Node and the PC wallet, built into
/// this app (ios/build-node.sh). It keeps DBNC's block chain on the phone, connects out to the
/// network's public nodes (it never takes incoming connections), and holds the wallet. iPhones
/// pause apps in the background, so the node runs while the wallet is open.
final class Node {
    static let shared = Node()

    enum Network: String { case main, regtest }

    struct RpcError: LocalizedError {
        let code: Int
        let message: String
        var errorDescription: String? { message }
    }

    /// DBNC Node uses 24199 on Android; the wallet's node has always used 24198.
    static let mainRpcPort = 24198
    static let explorer = "https://dabn420.github.io/Dabn-Coin-DBNC-/explorer/"

    private(set) var network: Network = .main
    private(set) var rpcPort = Node.mainRpcPort
    private(set) var dataDir: URL = Node.defaultDataDir
    private var thread: Thread?
    private let lock = NSLock()
    private var _exitStatus: Int32?
    /// Set when the node has stopped (it can't be started again until the app restarts).
    var exitStatus: Int32? { lock.lock(); defer { lock.unlock() }; return _exitStatus }
    var started: Bool { lock.lock(); defer { lock.unlock() }; return thread != nil }

    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = 30
        c.timeoutIntervalForResource = 3600
        c.httpMaximumConnectionsPerHost = 4
        c.waitsForConnectivity = false
        return URLSession(configuration: c)
    }()

    static var defaultDataDir: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return base.appendingPathComponent("DBNC", isDirectory: true)
    }

    /// Extra nodes (host:port), for home Wi-Fi where the public address doesn't loop back.
    static var extraNodes: [String] {
        get { UserDefaults.standard.stringArray(forKey: "extra_nodes") ?? [] }
        set { UserDefaults.standard.set(newValue, forKey: "extra_nodes") }
    }

    /// Checks typed extra nodes. Returns the cleaned list, or what is wrong.
    static func parseExtraNodes(_ text: String) -> Result<[String], RpcError> {
        var out: [String] = []
        let parts = text.components(separatedBy: CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: ",;")))
        for var part in parts where !part.isEmpty {
            if part.hasPrefix("addnode=") { part.removeFirst(8) }
            var host = part, port = "24200"
            if let colon = part.lastIndex(of: ":") {
                host = String(part[..<colon])
                port = String(part[part.index(after: colon)...])
            }
            let hostOK = host.range(of: "^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$", options: .regularExpression) != nil
            guard hostOK else { return .failure(RpcError(code: 0, message: "\"\(part)\" should look like 10.0.0.44:24200.")) }
            guard let p = Int(port), (1...65535).contains(p) else {
                return .failure(RpcError(code: 0, message: "\"\(part)\" has a bad port number."))
            }
            out.append("\(host):\(p)")
        }
        return .success(out)
    }

    // MARK: - starting

    /// Starts the node once per app launch. Tests pass .regtest and a data folder of their own.
    func start(network: Network = .main, rpcPort: Int = Node.mainRpcPort, dataDir: URL = Node.defaultDataDir) {
        lock.lock()
        defer { lock.unlock() }
        guard thread == nil else { return }
        self.network = network
        self.rpcPort = rpcPort
        self.dataDir = dataDir
        var dir = dataDir
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        // The chain can be downloaded again and the wallet comes back from the 12 words: keep it out of iCloud backups.
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? dir.setResourceValues(values)

        var args = ["dabncoind",
                    "-datadir=\(dataDir.path)",
                    "-rpcport=\(rpcPort)",
                    "-server=1",
                    "-listen=0",
                    "-listenonion=0",
                    "-rpcbind=127.0.0.1",
                    "-rpcallowip=127.0.0.1",
                    "-dbcache=16",
                    "-maxmempool=16",
                    "-maxconnections=12",
                    "-printtoconsole=0",
                    "-shrinkdebugfile=1",
                    "-fallbackfee=0.00002"]
        if network == .regtest {
            args += ["-regtest", "-connect=0"]
        } else {
            args += Node.extraNodes.map { "-addnode=\($0)" }
        }
        let t = Thread { [weak self] in
            var cargs: [UnsafeMutablePointer<CChar>?] = args.map { strdup($0) }
            cargs.append(nil)
            let status = dbnc_ios_node_main(Int32(args.count), &cargs)
            for p in cargs { free(p) }
            guard let self else { return }
            self.lock.lock()
            self._exitStatus = status
            self.lock.unlock()
        }
        t.name = "dbnc-node"
        t.stackSize = 16 << 20
        t.qualityOfService = .userInitiated
        thread = t
        t.start()
    }

    /// Asks the node to save everything and stop (when the app is closing).
    func stop() async {
        _ = try? await rpc("stop", timeout: 10)
    }

    private var cookieFile: URL {
        network == .regtest
            ? dataDir.appendingPathComponent("regtest/.cookie")
            : dataDir.appendingPathComponent(".cookie")
    }

    // MARK: - RPC

    /// Calls the node. params is an array, or a dictionary of named parameters.
    func rpc(_ method: String, _ params: Any = [Any](), timeout: TimeInterval = 30) async throws -> Any {
        try await call(path: "/", method: method, params: params, timeout: timeout)
    }

    /// Calls the node on behalf of the wallet.
    func wallet(_ method: String, _ params: Any = [Any](), timeout: TimeInterval = 30) async throws -> Any {
        try await call(path: "/wallet/\(Node.walletName)", method: method, params: params, timeout: timeout)
    }

    static var walletName: String {
        get { UserDefaults.standard.string(forKey: "wallet_name") ?? "dbnc" }
        set { UserDefaults.standard.set(newValue, forKey: "wallet_name") }
    }

    private func call(path: String, method: String, params: Any, timeout: TimeInterval) async throws -> Any {
        if let status = exitStatus {
            throw RpcError(code: -1, message: "The wallet's node has stopped (\(status)). Close the app completely and open it again.")
        }
        guard let auth = try? String(contentsOf: cookieFile, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines),
              !auth.isEmpty else {
            throw RpcError(code: -28, message: "The wallet's node is starting")
        }
        var req = URLRequest(url: URL(string: "http://127.0.0.1:\(rpcPort)\(path)")!)
        req.httpMethod = "POST"
        req.timeoutInterval = timeout
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Basic " + Data(auth.utf8).base64EncodedString(), forHTTPHeaderField: "Authorization")
        let body: [String: Any] = ["jsonrpc": "1.0", "id": "wallet", "method": method, "params": params]
        req.httpBody = try JSONSerialization.data(withJSONObject: body)
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: req)
        } catch let e as URLError where [.cannotConnectToHost, .networkConnectionLost, .notConnectedToInternet, .timedOut].contains(e.code) {
            if e.code == .timedOut && timeout > 30 { throw RpcError(code: -1, message: "The node took too long to answer.") }
            throw RpcError(code: -28, message: "The wallet's node is starting")
        }
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard let reply = try? JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed]) as? [String: Any] else {
            if code == 401 { throw RpcError(code: -28, message: "The wallet's node is starting") }
            throw RpcError(code: -1, message: "Unexpected answer from the node (HTTP \(code))")
        }
        if let err = reply["error"] as? [String: Any] {
            throw RpcError(code: (err["code"] as? Int) ?? -1, message: (err["message"] as? String) ?? "RPC error")
        }
        return reply["result"] ?? NSNull()
    }

    /// Waits until the node answers (it takes a few seconds to start).
    func waitReady(timeout: TimeInterval) async throws {
        let end = Date().addingTimeInterval(timeout)
        var last: Error?
        while Date() < end {
            do {
                _ = try await rpc("getblockchaininfo")
                return
            } catch {
                last = error
                if exitStatus != nil { throw error }
            }
            try await Task.sleep(nanoseconds: 1_000_000_000)
        }
        throw RpcError(code: -1, message: "The wallet's node did not start: \(last?.localizedDescription ?? "timeout")")
    }

    /// Loads the wallet into the node if it isn't loaded yet (the node also loads it at startup).
    func ensureLoaded() async throws {
        do {
            _ = try await wallet("getwalletinfo")
        } catch let e as RpcError where e.code == -18 {
            do {
                _ = try await rpc("loadwallet", [Node.walletName], timeout: 300)
            } catch let e2 as RpcError where e2.code == -35 {
                // already loaded
            }
        }
    }

    // MARK: - creating the wallet

    /// Creates the node's wallet from a recovery phrase: a blank descriptor wallet, encrypted with
    /// a random passphrase (kept in the iPhone's Keychain), holding DBNC's two descriptors.
    /// - Parameter restoring: true to look through the whole chain for past payments.
    func createWallet(words: [String], restoring: Bool) async throws {
        try await waitReady(timeout: 180)
        // Pick a wallet name not used yet on this phone (an earlier setup may have stopped halfway).
        let dir = try await rpc("listwalletdir") as? [String: Any]
        let existing = Set(((dir?["wallets"] as? [[String: Any]]) ?? []).compactMap { $0["name"] as? String })
        var name = "dbnc"
        var n = 2
        while existing.contains(name) { name = "dbnc-\(n)"; n += 1 }

        var raw = [UInt8](repeating: 0, count: 32)
        _ = SecRandomCopyBytes(kSecRandomDefault, raw.count, &raw)
        let pass = Data(raw).base64EncodedString()
        raw.resetBytes()
        let xprv = Seed.masterXprv(Seed.toSeed(words), testnet: network != .main)
        let descs = Seed.descriptors(xprv)

        _ = try await call(path: "/", method: "createwallet", params: [
            "wallet_name": name, "blank": true, "passphrase": pass, "load_on_startup": true,
        ], timeout: 120)
        Node.walletName = name

        _ = try await call(path: "/wallet/\(name)", method: "walletpassphrase", params: [pass, 600], timeout: 60)
        do {
            var req: [[String: Any]] = []
            for (i, d) in descs.enumerated() {
                let info = try await rpc("getdescriptorinfo", [d]) as? [String: Any]
                let checksum = (info?["checksum"] as? String) ?? ""
                req.append([
                    "desc": "\(d)#\(checksum)",
                    "active": true,
                    "internal": i == 1,
                    "timestamp": restoring ? 0 as Any : "now" as Any,
                ])
            }
            let result = try await call(path: "/wallet/\(name)", method: "importdescriptors", params: [req], timeout: 3600) as? [[String: Any]] ?? []
            for r in result where (r["success"] as? Bool) != true {
                let msg = ((r["error"] as? [String: Any])?["message"] as? String) ?? "\(r)"
                throw RpcError(code: -1, message: "Could not add the wallet's keys: \(msg)")
            }
        } catch {
            _ = try? await call(path: "/wallet/\(name)", method: "walletlock", params: [Any](), timeout: 30)
            throw error
        }
        _ = try? await call(path: "/wallet/\(name)", method: "walletlock", params: [Any](), timeout: 30)
        try Vault.save(phrase: words.joined(separator: " "), passphrase: pass)
    }

    /// Unlocks the wallet for a moment, runs the step, and locks it again.
    func withUnlocked<T>(_ step: () async throws -> T) async throws -> T {
        let pass = try Vault.passphrase()
        _ = try await wallet("walletpassphrase", [pass, 60])
        do {
            let r = try await step()
            _ = try? await wallet("walletlock")
            return r
        } catch {
            _ = try? await wallet("walletlock")
            throw error
        }
    }

    // MARK: - payments

    /// The DBNC fee rate used for payments, in satoshis per virtual byte.
    static let feeRate = 2

    /// The network fee a payment would cost, without sending it.
    func previewFee(to address: String, sats: Int64, sendAll: Bool) async throws -> Int64 {
        var options: [String: Any] = ["fee_rate": Node.feeRate]
        if sendAll { options["subtractFeeFromOutputs"] = [0] }
        let psbt = try await wallet("walletcreatefundedpsbt", [
            "inputs": [Any](),
            "outputs": [[address: Amount.string(sats)]],
            "options": options,
        ]) as? [String: Any]
        return Amount.sats(psbt?["fee"])
    }

    /// Sends a payment and returns its transaction id.
    func send(to address: String, sats: Int64, sendAll: Bool) async throws -> String {
        try await withUnlocked {
            let txid = try await self.wallet("sendtoaddress", [
                "address": address,
                "amount": Amount.string(sats),
                "subtractfeefromamount": sendAll,
                "fee_rate": Node.feeRate,
            ], timeout: 120)
            return (txid as? String) ?? ""
        }
    }

    /// The address to show for receiving: the last one, or a new one once the last has been paid.
    func receiveAddress(forceNew: Bool) async throws -> String {
        try await waitReady(timeout: 60)
        try await ensureLoaded()
        let key = "receive_address_\(network.rawValue)"
        if let last = UserDefaults.standard.string(forKey: key), !forceNew {
            let got = try await wallet("getreceivedbyaddress", [last, 0])
            if Amount.sats(got) == 0 { return last }
        }
        let a = try await wallet("getnewaddress", ["label": "", "address_type": "bech32"]) as? String ?? ""
        UserDefaults.standard.set(a, forKey: key)
        return a
    }
}
