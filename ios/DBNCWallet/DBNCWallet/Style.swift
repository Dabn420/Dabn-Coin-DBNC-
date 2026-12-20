import CoreImage
import CoreImage.CIFilterBuiltins
import SwiftUI
import UIKit

/// The Dabns Domain look, the same as DBNC Wallet and DBNC Node on Android.
enum Theme {
    static let bg = Color(hex: 0x1e1a14)
    static let panel = Color(hex: 0x2b251c)
    static let edge = Color(hex: 0x6b5e4a)
    static let text = Color(hex: 0xd8c8a8)
    static let bright = Color(hex: 0xf3e6c8)
    static let muted = Color(hex: 0x9a8d75)
    static let gold = Color(hex: 0xffcf3f)
    static let bad = Color(hex: 0xff9a7a)
    static let good = Color(hex: 0xb5d98a)
    static let field = Color(hex: 0x3a3226)

    static func serif(_ size: CGFloat, bold: Bool = false) -> Font {
        .system(size: size, weight: bold ? .bold : .regular, design: .serif)
    }
}

extension Color {
    init(hex: UInt32) {
        self.init(red: Double((hex >> 16) & 0xff) / 255, green: Double((hex >> 8) & 0xff) / 255, blue: Double(hex & 0xff) / 255)
    }
}

/// DBNC amounts: 1 DBNC = 100,000,000 of the smallest unit ("sats").
enum Amount {
    /// 150000000 -> "1.5"
    static func string(_ sats: Int64) -> String {
        let neg = sats < 0
        let v = sats.magnitude
        let whole = v / 100_000_000, frac = v % 100_000_000
        var s = String(whole)
        if frac > 0 {
            var f = String(frac)
            f = String(repeating: "0", count: 8 - f.count) + f
            while f.hasSuffix("0") { f.removeLast() }
            s += "." + f
        }
        return (neg ? "−" : "") + s
    }

    /// A JSON amount from the node (a number of DBNC) in sats.
    static func sats(_ value: Any?) -> Int64 {
        if let n = value as? NSNumber {
            // The node writes at most 8 decimals: scale in decimal and round to whole sats.
            var x = n.decimalValue * 100_000_000
            var r = Decimal()
            NSDecimalRound(&r, &x, 0, .plain)
            return NSDecimalNumber(decimal: r).int64Value
        }
        if let s = value as? String { return parse(s) ?? 0 }
        return 0
    }

    /// "1.5" -> 150000000, or nil if it isn't a valid DBNC amount.
    static func parse(_ text: String) -> Int64? {
        let t = text.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: ",", with: ".")
        guard t.range(of: "^([0-9]{1,9}(\\.[0-9]{0,8})?|\\.[0-9]{1,8})$", options: .regularExpression) != nil else { return nil }
        let parts = t.split(separator: ".", omittingEmptySubsequences: false)
        let whole = Int64(parts[0].isEmpty ? "0" : String(parts[0])) ?? 0
        var frac = parts.count > 1 ? String(parts[1]) : ""
        frac += String(repeating: "0", count: 8 - frac.count)
        return whole * 100_000_000 + (Int64(frac) ?? 0)
    }
}

/// "dabncoin:dbnc1q…?amount=1.5" (or a bare address) -> (address, amount text)
func parsePaymentText(_ text: String) -> (address: String, amount: String?) {
    var t = text.trimmingCharacters(in: .whitespacesAndNewlines)
    for scheme in ["dabncoin:", "dbnc:"] where t.lowercased().hasPrefix(scheme) {
        t.removeFirst(scheme.count)
        break
    }
    if t.hasPrefix("//") { t.removeFirst(2) }
    var amount: String?
    if let q = t.firstIndex(of: "?") {
        for kv in t[t.index(after: q)...].split(separator: "&") where kv.hasPrefix("amount=") {
            amount = String(kv.dropFirst(7))
        }
        t = String(t[..<q])
    }
    return (t, amount)
}

func shortAddress(_ a: String?) -> String {
    guard let a, a.count > 16 else { return a ?? "an address" }
    return "\(a.prefix(10))…\(a.suffix(6))"
}

/// A QR code: dark squares on a light background with a quiet border, as scanners expect.
func qrImage(_ text: String) -> UIImage? {
    let f = CIFilter.qrCodeGenerator()
    f.message = Data(text.utf8)
    f.correctionLevel = "M"
    guard let out = f.outputImage else { return nil }
    let scaled = out.transformed(by: CGAffineTransform(scaleX: 10, y: 10))
    guard let cg = CIContext().createCGImage(scaled, from: scaled.extent) else { return nil }
    return UIImage(cgImage: cg)
}

// MARK: - building blocks

struct Panel<Content: View>: View {
    let title: String?
    @ViewBuilder var content: Content

    init(_ title: String? = nil, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let title {
                Text(title).font(Theme.serif(19, bold: true)).foregroundColor(Theme.gold)
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Theme.panel)
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(Theme.edge, lineWidth: 1.5))
        .clipShape(RoundedRectangle(cornerRadius: 14))
    }
}

struct GoldButton: View {
    let title: String
    var filled = true
    var action: () -> Void

    init(_ title: String, filled: Bool = true, action: @escaping () -> Void) {
        self.title = title
        self.filled = filled
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(Theme.serif(17, bold: true))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 13)
                .foregroundColor(filled ? Theme.bg : Theme.gold)
                .background(filled ? Theme.gold : Theme.panel)
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.gold, lineWidth: filled ? 0 : 1.5))
                .clipShape(RoundedRectangle(cornerRadius: 12))
        }
        .buttonStyle(.plain)
    }
}

struct FieldStyle: ViewModifier {
    func body(content: Content) -> some View {
        content
            .font(Theme.serif(17))
            .foregroundColor(Theme.bright)
            .padding(12)
            .background(Theme.field)
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Theme.edge, lineWidth: 1))
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
    }
}

extension View {
    func dbncField() -> some View { modifier(FieldStyle()) }

    /// A screen: the Dabns Domain background and a scrolling column.
    func dbncScreen() -> some View {
        self
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .background(Theme.bg.ignoresSafeArea())
    }
}

struct Header: View {
    var body: some View {
        HStack(spacing: 12) {
            Image("Coin").resizable().frame(width: 46, height: 46)
            VStack(alignment: .leading, spacing: 2) {
                Text("DBNC WALLET").font(Theme.serif(26, bold: true)).foregroundColor(Theme.gold)
                Text("Dabn Coin · Dabns Domain").font(Theme.serif(13)).foregroundColor(Theme.muted)
            }
            Spacer()
        }
    }
}
