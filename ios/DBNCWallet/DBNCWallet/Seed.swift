import CommonCrypto
import Foundation
import Security

/// The 12-word recovery phrase (BIP39) and the wallet's master key (BIP32).
///
/// The phrase is turned into a master private key ("xprv"). The node's wallet derives every
/// address from it along DBNC's own path, m/84'/4200'/0' (native SegWit, dbnc1q… addresses),
/// so the same 12 words always bring back the same addresses, on iPhone, Android or a PC.
enum Seed {
    /// DBNC's registered BIP44 coin type (SLIP-0044).
    static let coinType = 4200
    /// Extended private key versions: main network (xprv) and test networks (tprv), as in DBNC's chainparams.
    static let mainVersion: [UInt8] = [0x04, 0x88, 0xAD, 0xE4]
    static let testVersion: [UInt8] = [0x04, 0x35, 0x83, 0x94]

    private static let curveOrder: [UInt8] = Array(hex: "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141")

    /// The English BIP39 word list, from the app bundle.
    static let wordlist: [String] = {
        guard let url = Bundle.main.url(forResource: "bip39-english", withExtension: "txt")
                ?? Bundle(for: BundleMarker.self).url(forResource: "bip39-english", withExtension: "txt"),
              let text = try? String(contentsOf: url, encoding: .utf8) else { return [] }
        return text.split(whereSeparator: \.isNewline).map { String($0).trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
    }()

    /// A new random 12-word phrase.
    static func generate(wordlist: [String] = Seed.wordlist) -> [String] {
        var entropy = [UInt8](repeating: 0, count: 16)
        let status = SecRandomCopyBytes(kSecRandomDefault, entropy.count, &entropy)
        precondition(status == errSecSuccess, "no secure random numbers")
        defer { entropy.resetBytes() }
        return fromEntropy(entropy, wordlist: wordlist)
    }

    static func fromEntropy(_ entropy: [UInt8], wordlist: [String] = Seed.wordlist) -> [String] {
        precondition(entropy.count % 4 == 0 && (16...32).contains(entropy.count), "entropy must be 16 to 32 bytes, a multiple of 4")
        let hash = sha256(entropy)
        let entBits = entropy.count * 8, csBits = entBits / 32, total = entBits + csBits
        var words: [String] = []
        for i in 0..<(total / 11) {
            var index = 0
            for b in 0..<11 {
                let bit = i * 11 + b
                let v = bit < entBits ? bitAt(entropy, bit) : bitAt(hash, bit - entBits)
                index = (index << 1) | v
            }
            words.append(wordlist[index])
        }
        return words
    }

    private static func bitAt(_ data: [UInt8], _ bit: Int) -> Int {
        Int((data[bit / 8] >> (7 - UInt8(bit % 8))) & 1)
    }

    /// Splits typed text into lower-case words.
    static func words(_ text: String) -> [String] {
        text.lowercased()
            .components(separatedBy: CharacterSet.whitespacesAndNewlines.union(CharacterSet(charactersIn: ",.;")))
            .filter { !$0.isEmpty }
    }

    /// nil when the phrase is a valid BIP39 phrase, or a message saying what is wrong.
    static func check(_ words: [String], wordlist: [String] = Seed.wordlist) -> String? {
        let n = words.count
        guard [12, 15, 18, 21, 24].contains(n) else {
            return "A recovery phrase has 12 words (or 24). You entered \(n)."
        }
        var idx: [Int] = []
        for (i, w) in words.enumerated() {
            guard let k = wordlist.firstIndex(of: w) else {
                return "Word \(i + 1) (\"\(w)\") is not a recovery-phrase word. Check the spelling."
            }
            idx.append(k)
        }
        let total = n * 11, csBits = total / 33, entBits = total - csBits
        var entropy = [UInt8](repeating: 0, count: entBits / 8)
        var cs = 0
        for bit in 0..<total {
            let v = (idx[bit / 11] >> (10 - bit % 11)) & 1
            if bit < entBits {
                if v == 1 { entropy[bit / 8] |= UInt8(1 << (7 - bit % 8)) }
            } else {
                cs = (cs << 1) | v
            }
        }
        let hash = sha256(entropy)
        let expected = Int(hash[0]) >> (8 - csBits)
        if cs != expected {
            return "These words don't form a valid recovery phrase. Check that every word is right and in the right order."
        }
        return nil
    }

    /// The 64-byte BIP39 seed: PBKDF2-HMAC-SHA512, 2048 rounds, salt "mnemonic" + passphrase.
    static func toSeed(_ words: [String], passphrase: String = "") -> [UInt8] {
        let phrase = words.joined(separator: " ").decomposedStringWithCompatibilityMapping
        let salt = "mnemonic" + passphrase.decomposedStringWithCompatibilityMapping
        return pbkdf2(.sha512, password: Array(phrase.utf8), salt: Array(salt.utf8), rounds: 2048, length: 64)
    }

    /// The BIP32 master private key for a seed, written as an xprv (or tprv on test networks).
    static func masterXprv(_ seed: [UInt8], testnet: Bool = false) -> String {
        var i = hmac(.sha512, key: Array("Bitcoin seed".utf8), data: seed)
        defer { i.resetBytes() }
        let key = Array(i[0..<32]), chain = Array(i[32..<64])
        precondition(key.contains { $0 != 0 } && key.lexicographicallyPrecedes(curveOrder),
                     "invalid master key (probability below 1 in 2^127)")
        var out: [UInt8] = testnet ? testVersion : mainVersion
        out.append(0)                                   // depth
        out += [0, 0, 0, 0]                             // parent fingerprint
        out += [0, 0, 0, 0]                             // child number
        out += chain
        out.append(0)
        out += key
        defer { out.resetBytes() }
        return base58check(out)
    }

    /// The wallet's two descriptors (receiving and change addresses) for a master key.
    static func descriptors(_ xprv: String) -> [String] {
        let base = "\(xprv)/84h/\(coinType)h/0h/"
        return ["wpkh(\(base)0/*)", "wpkh(\(base)1/*)"]
    }

    // MARK: - helpers

    enum Digest { case sha256, sha512 }

    static func sha256(_ data: [UInt8]) -> [UInt8] {
        var out = [UInt8](repeating: 0, count: Int(CC_SHA256_DIGEST_LENGTH))
        _ = CC_SHA256(data, CC_LONG(data.count), &out)
        return out
    }

    static func hmac(_ digest: Digest, key: [UInt8], data: [UInt8]) -> [UInt8] {
        let (alg, len) = digest == .sha512
            ? (CCHmacAlgorithm(kCCHmacAlgSHA512), Int(CC_SHA512_DIGEST_LENGTH))
            : (CCHmacAlgorithm(kCCHmacAlgSHA256), Int(CC_SHA256_DIGEST_LENGTH))
        var out = [UInt8](repeating: 0, count: len)
        CCHmac(alg, key, key.count, data, data.count, &out)
        return out
    }

    static func pbkdf2(_ digest: Digest, password: [UInt8], salt: [UInt8], rounds: Int, length: Int) -> [UInt8] {
        var out = [UInt8](repeating: 0, count: length)
        let prf = digest == .sha512 ? CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA512) : CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256)
        let status = password.withUnsafeBufferPointer { pw in
            pw.baseAddress!.withMemoryRebound(to: Int8.self, capacity: max(pw.count, 1)) { pwp in
                CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2), pwp, password.count,
                                     salt, salt.count, prf, UInt32(rounds), &out, length)
            }
        }
        precondition(status == kCCSuccess, "PBKDF2 failed")
        return out
    }

    private static let b58 = Array("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")

    static func base58check(_ payload: [UInt8]) -> String {
        let data = payload + Array(sha256(sha256(payload)).prefix(4))
        // Repeated division of the big-endian number by 58.
        var digits: [Int] = []
        var num = data.map { Int($0) }
        var start = num.firstIndex { $0 != 0 } ?? num.count
        let zeros = start
        while start < num.count {
            var rem = 0
            for k in start..<num.count {
                let v = rem * 256 + num[k]
                num[k] = v / 58
                rem = v % 58
            }
            digits.append(rem)
            while start < num.count && num[start] == 0 { start += 1 }
        }
        return String(repeating: "1", count: zeros) + String(digits.reversed().map { b58[$0] })
    }
}

/// Lets the tests find the word list when the app bundle isn't the main bundle.
final class BundleMarker {}

extension Array where Element == UInt8 {
    init(hex: String) {
        var bytes: [UInt8] = []
        var chars = [Character](hex)
        if chars.count % 2 == 1 { chars.insert("0", at: 0) }
        for i in stride(from: 0, to: chars.count, by: 2) {
            bytes.append(UInt8(String(chars[i...i + 1]), radix: 16) ?? 0)
        }
        self = bytes
    }

    var hex: String { map { String(format: "%02x", $0) }.joined() }

    mutating func resetBytes() {
        for i in indices { self[i] = 0 }
    }
}
