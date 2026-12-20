import XCTest
@testable import DBNCWallet

/// The recovery phrase and master key, against the published BIP39 test vectors (the same file
/// the Android wallet's tests use), so both apps turn the same 12 words into the same keys.
final class SeedTests: XCTestCase {
    private func vectors() throws -> [[String]] {
        let url = try XCTUnwrap(Bundle(for: SeedTests.self).url(forResource: "bip39-vectors", withExtension: "json"))
        let obj = try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: [[String]]]
        return try XCTUnwrap(obj?["english"])
    }

    func testWordList() {
        XCTAssertEqual(Seed.wordlist.count, 2048)
        XCTAssertEqual(Seed.wordlist.first, "abandon")
        XCTAssertEqual(Seed.wordlist.last, "zoo")
    }

    func testVectors() throws {
        let all = try vectors()
        XCTAssertEqual(all.count, 24)
        for v in all {
            let words = v[1].split(separator: " ").map(String.init)
            XCTAssertEqual(Seed.fromEntropy(Array(hex: v[0])), words, v[1])
            XCTAssertNil(Seed.check(words), v[1])
            let seed = Seed.toSeed(words, passphrase: "TREZOR")
            XCTAssertEqual(seed.hex, v[2], v[1])
            XCTAssertEqual(Seed.masterXprv(seed), v[3], v[1])
        }
    }

    /// The phrase the wallet tests use: its master key, as worked out by the DBNC node on a PC.
    func testNoPassphrase() {
        let words = Array(repeating: "abandon", count: 11) + ["about"]
        XCTAssertEqual(Seed.masterXprv(Seed.toSeed(words)),
                       "xprv9s21ZrQH143K3GJpoapnV8SFfukcVBSfeCficPSGfubmSFDxo1kuHnLisriDvSnRRuL2Qrg5ggqHKNVpxR86QEC8w35uxmGoggxtQTPvfUu")
        XCTAssertEqual(Seed.masterXprv(Seed.toSeed(words), testnet: true),
                       "tprv8ZgxMBicQKsPe5YMU9gHen4Ez3ApihUfykaqUorj9t6FDqy3nP6eoXiAo2ssvpAjoLroQxHqr3R5nE3a5dU3DHTjTgJDd7zrbniJr6nrCzd")
        XCTAssertEqual(Seed.descriptors("X")[0], "wpkh(X/84h/4200h/0h/0/*)")
        XCTAssertEqual(Seed.descriptors("X")[1], "wpkh(X/84h/4200h/0h/1/*)")
    }

    func testCheckFindsMistakes() {
        var words = Array(repeating: "abandon", count: 11) + ["about"]
        XCTAssertNil(Seed.check(words))
        words[11] = "abandon"
        XCTAssertNotNil(Seed.check(words), "bad checksum")
        XCTAssertNotNil(Seed.check(Array(words.prefix(11))), "11 words")
        words[3] = "notaword"
        XCTAssertTrue(Seed.check(words)?.contains("Word 4") ?? false)
        XCTAssertEqual(Seed.words("  Abandon, ABOUT\nzoo "), ["abandon", "about", "zoo"])
    }

    func testGenerate() {
        let a = Seed.generate(), b = Seed.generate()
        XCTAssertEqual(a.count, 12)
        XCTAssertNil(Seed.check(a))
        XCTAssertNotEqual(a, b)
    }

    func testAmounts() {
        XCTAssertEqual(Amount.string(150_000_000), "1.5")
        XCTAssertEqual(Amount.string(282), "0.00000282")
        XCTAssertEqual(Amount.string(2_520_000_000), "25.2")
        XCTAssertEqual(Amount.string(42_042_000_000_000_000), "420420000")
        XCTAssertEqual(Amount.parse("1.5"), 150_000_000)
        XCTAssertEqual(Amount.parse("0,00000282"), 282)
        XCTAssertEqual(Amount.parse(".5"), 50_000_000)
        XCTAssertNil(Amount.parse("1.123456789"))
        XCTAssertNil(Amount.parse("abc"))
        XCTAssertEqual(Amount.sats(NSNumber(value: 25.2)), 2_520_000_000)
        XCTAssertEqual(Amount.sats(NSNumber(value: 0.1)), 10_000_000)
        XCTAssertEqual(Amount.sats(NSNumber(value: 0.00000282)), 282)
        let p = parsePaymentText("dabncoin:dbnc1qabc?amount=2.5&label=x")
        XCTAssertEqual(p.address, "dbnc1qabc")
        XCTAssertEqual(p.amount, "2.5")
    }

    func testPin() throws {
        XCTAssertNotNil(Pin.problem("123"))
        XCTAssertNotNil(Pin.problem("1111"))
        XCTAssertNotNil(Pin.problem("1234"))
        XCTAssertNil(Pin.problem("2580"))
        try Pin.set("2580")
        XCTAssertFalse(Pin.check("2581"))
        XCTAssertTrue(Pin.check("2580"))
    }
}
