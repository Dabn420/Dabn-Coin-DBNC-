import Foundation
import LocalAuthentication
import Security

/// Small wrapper around the iPhone's Keychain. Items stay on this device only (not in backups,
/// not synced to iCloud) and can only be read while the phone is unlocked.
enum Keychain {
    private static let service = "com.dabnsdomain.dbncwallet"

    static func set(_ key: String, _ value: Data) throws {
        delete(key)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecValueData as String: value,
        ]
        let status = SecItemAdd(query as CFDictionary, nil)
        guard status == errSecSuccess else {
            throw Node.RpcError(code: Int(status), message: "Couldn't save to the iPhone's Keychain (\(status)).")
        }
    }

    static func get(_ key: String) -> Data? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var out: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess else { return nil }
        return out as? Data
    }

    @discardableResult
    static func delete(_ key: String) -> Bool {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: key,
        ]
        return SecItemDelete(query as CFDictionary) == errSecSuccess
    }
}

/// The recovery phrase and the wallet's random passphrase, kept in the Keychain.
enum Vault {
    static var hasWallet: Bool { Keychain.get("phrase") != nil && Keychain.get("passphrase") != nil }

    static func save(phrase: String, passphrase: String) throws {
        try Keychain.set("phrase", Data(phrase.utf8))
        try Keychain.set("passphrase", Data(passphrase.utf8))
    }

    static func phrase() throws -> String {
        guard let d = Keychain.get("phrase"), let s = String(data: d, encoding: .utf8) else {
            throw Node.RpcError(code: -1, message: "The recovery phrase isn't on this phone.")
        }
        return s
    }

    static func passphrase() throws -> String {
        guard let d = Keychain.get("passphrase"), let s = String(data: d, encoding: .utf8) else {
            throw Node.RpcError(code: -1, message: "The wallet's key isn't on this phone.")
        }
        return s
    }
}

/// The app's PIN: 4 to 8 digits, stored only as a slow salted hash, with growing waits after
/// 5 wrong tries.
enum Pin {
    private static let rounds = 50_000

    static var isSet: Bool { Keychain.get("pin_hash") != nil }

    /// nil if the PIN is acceptable, or what is wrong with it.
    static func problem(_ pin: String) -> String? {
        guard pin.range(of: "^[0-9]{4,8}$", options: .regularExpression) != nil else { return "Use 4 to 8 digits." }
        if Set(pin).count == 1 { return "Pick a PIN that isn't the same digit repeated." }
        if "0123456789".contains(pin) || "9876543210".contains(pin) { return "Pick a PIN that isn't a simple run of digits." }
        return nil
    }

    static func set(_ pin: String) throws {
        var salt = [UInt8](repeating: 0, count: 16)
        _ = SecRandomCopyBytes(kSecRandomDefault, salt.count, &salt)
        try Keychain.set("pin_salt", Data(salt))
        try Keychain.set("pin_hash", Data(hash(pin, salt)))
        UserDefaults.standard.set(0, forKey: "pin_fails")
        UserDefaults.standard.set(0.0, forKey: "pin_wait_until")
    }

    private static func hash(_ pin: String, _ salt: [UInt8]) -> [UInt8] {
        Seed.pbkdf2(.sha256, password: Array(pin.utf8), salt: salt, rounds: rounds, length: 32)
    }

    /// Seconds to wait before the next try is allowed (0 when a try is allowed now).
    static var waitSeconds: TimeInterval {
        max(0, UserDefaults.standard.double(forKey: "pin_wait_until") - Date().timeIntervalSince1970)
    }

    /// Checks a PIN. Slow on purpose: call it off the main thread.
    static func check(_ pin: String) -> Bool {
        guard waitSeconds <= 0, let salt = Keychain.get("pin_salt"), let want = Keychain.get("pin_hash") else { return false }
        let got = hash(pin, Array(salt))
        // Constant-time comparison.
        var diff: UInt8 = want.count == got.count ? 0 : 1
        for (a, b) in zip(Array(want), got) { diff |= a ^ b }
        let d = UserDefaults.standard
        if diff == 0 {
            d.set(0, forKey: "pin_fails")
            d.set(0.0, forKey: "pin_wait_until")
            return true
        }
        let fails = d.integer(forKey: "pin_fails") + 1
        let wait: TimeInterval = fails < 5 ? 0 : min(30 * pow(2, Double(min(fails - 5, 7))), 3600)
        d.set(fails, forKey: "pin_fails")
        d.set(Date().timeIntervalSince1970 + wait, forKey: "pin_wait_until")
        return false
    }

    /// Face ID (or Touch ID) for unlocking and approving payments.
    static var biometrics: Bool {
        get { UserDefaults.standard.bool(forKey: "biometrics") }
        set { UserDefaults.standard.set(newValue, forKey: "biometrics") }
    }

    static var biometricsAvailable: Bool {
        LAContext().canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
    }

    static var biometricsName: String {
        let c = LAContext()
        _ = c.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
        return c.biometryType == .touchID ? "Touch ID" : "Face ID"
    }

    static func askBiometrics(reason: String) async -> Bool {
        let c = LAContext()
        c.localizedFallbackTitle = "Use PIN"
        return (try? await c.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: reason)) ?? false
    }
}

/// Saved addresses (the address book).
struct Contact: Codable, Hashable, Identifiable {
    var name: String
    var address: String
    var id: String { address }
}

enum Contacts {
    static var all: [Contact] {
        guard let d = UserDefaults.standard.data(forKey: "contacts"),
              let list = try? JSONDecoder().decode([Contact].self, from: d) else { return [] }
        return list.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    private static func store(_ list: [Contact]) {
        UserDefaults.standard.set(try? JSONEncoder().encode(list), forKey: "contacts")
    }

    static func put(name: String, address: String) {
        var list = all.filter { $0.address != address }
        list.append(Contact(name: name, address: address))
        store(list)
    }

    static func remove(address: String) {
        store(all.filter { $0.address != address })
    }

    static func name(for address: String?) -> String? {
        guard let address else { return nil }
        return all.first { $0.address == address }?.name
    }
}
