import SwiftUI
import UIKit

struct HomeView: View {
    @EnvironmentObject var model: WalletModel

    var body: some View {
        NavigationStack(path: $model.path) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    Header()
                    Panel {
                        Text("Balance").font(Theme.serif(15)).foregroundColor(Theme.muted)
                        Text(model.trusted >= 0 ? "\(Amount.string(model.trusted)) DBNC" : "–")
                            .font(Theme.serif(34, bold: true)).foregroundColor(Theme.gold)
                            .minimumScaleFactor(0.5).lineLimit(1)
                        ForEach(model.notes, id: \.self) { n in
                            Text(n).font(Theme.serif(14)).foregroundColor(Theme.text)
                        }
                        Text(model.syncText).font(Theme.serif(14)).foregroundColor(model.upToDate ? Theme.good : Theme.muted)
                        if let hint = model.hint {
                            Text(hint).font(Theme.serif(13)).foregroundColor(Theme.bad)
                        }
                    }
                    HStack(spacing: 12) {
                        GoldButton("Receive") { model.path.append(.receive) }
                        GoldButton("Send") { model.path.append(.send(address: nil, amount: nil)) }
                    }
                    HStack(spacing: 12) {
                        GoldButton("Address book", filled: false) { model.path.append(.contacts) }
                        GoldButton("Settings", filled: false) { model.path.append(.settings) }
                    }
                    Panel("Activity") {
                        if model.history.isEmpty {
                            Text("No payments yet.").font(Theme.serif(14)).foregroundColor(Theme.muted)
                        }
                        ForEach(model.history) { a in
                            Button { model.path.append(.activity(a)) } label: { ActivityRow(a: a) }
                                .buttonStyle(.plain)
                            Divider().background(Theme.edge)
                        }
                    }
                    Text("DBNC Wallet v\(appVersion) · your coins are kept on this phone")
                        .font(Theme.serif(12)).foregroundColor(Theme.muted).frame(maxWidth: .infinity)
                }
                .padding(20)
            }
            .refreshable { await model.poll() }
            .dbncScreen()
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: Route.self) { route in
                Group {
                    switch route {
                    case .receive: ReceiveView()
                    case .send(let address, let amount): SendView(initialAddress: address, initialAmount: amount)
                    case .sent(let txid, let address, let sats): SentView(txid: txid, address: address, sats: sats)
                    case .contacts: ContactsView(picking: nil)
                    case .settings: SettingsView()
                    case .activity(let a): ActivityView(a: a)
                    case .phrase: PhraseView(words: ((try? Vault.phrase()) ?? "").split(separator: " ").map(String.init), setup: false)
                    }
                }
                .toolbarBackground(Theme.bg, for: .navigationBar)
                .toolbarBackground(.visible, for: .navigationBar)
                .toolbarColorScheme(.dark, for: .navigationBar)
            }
        }
    }
}

var appVersion: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0" }

func openExplorer(_ fragment: String) {
    if let url = URL(string: Node.explorer + fragment) { UIApplication.shared.open(url) }
}

struct ActivityRow: View {
    let a: Activity

    var body: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 3) {
                Text(a.title).font(Theme.serif(15, bold: true)).foregroundColor(Theme.bright)
                Text(a.when).font(Theme.serif(12)).foregroundColor(a.confirmations <= 0 ? Theme.gold : Theme.muted)
            }
            Spacer()
            let s = a.shown
            Text((s > 0 ? "+" : "") + Amount.string(s))
                .font(Theme.serif(16, bold: true)).foregroundColor(a.color)
        }
        .padding(.vertical, 8)
        .contentShape(Rectangle())
    }
}

struct ActivityView: View {
    let a: Activity

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Panel(a.title) {
                    row("Amount", (a.shown >= 0 ? "+" : "") + Amount.string(a.shown) + " DBNC")
                    if a.sent && a.fee != 0 { row("Network fee", Amount.string(abs(a.fee)) + " DBNC") }
                    row("When", a.when)
                    if let addr = a.address {
                        Text("Address").font(Theme.serif(14)).foregroundColor(Theme.muted).padding(.top, 4)
                        Text(addr).font(.system(size: 14, design: .monospaced)).foregroundColor(Theme.bright).textSelection(.enabled)
                    }
                    Text("Transaction").font(Theme.serif(14)).foregroundColor(Theme.muted).padding(.top, 4)
                    Text(a.txid).font(.system(size: 12, design: .monospaced)).foregroundColor(Theme.muted).textSelection(.enabled)
                }
                GoldButton("Open in explorer", filled: false) { openExplorer("#/tx/\(a.txid)") }
            }
            .padding(20)
        }
        .dbncScreen()
        .navigationTitle("Payment")
    }

    private func row(_ k: String, _ v: String) -> some View {
        HStack { Text(k).foregroundColor(Theme.muted); Spacer(); Text(v).foregroundColor(Theme.bright) }.font(Theme.serif(15))
    }
}

struct ReceiveView: View {
    @State private var address: String?
    @State private var problem: String?
    @State private var amountText = ""
    @State private var copied = false

    private var uri: String? {
        guard let address else { return nil }
        if let s = Amount.parse(amountText), s > 0 { return "dabncoin:\(address)?amount=\(Amount.string(s))" }
        return "dabncoin:\(address)"
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Panel("Your address") {
                    Text("Share it or let someone scan the code. You get a fresh address after each payment; the old ones keep working.")
                        .font(Theme.serif(14)).foregroundColor(Theme.text)
                    if let uri, let img = qrImage(uri) {
                        Image(uiImage: img).interpolation(.none).resizable().scaledToFit()
                            .frame(width: 250, height: 250).frame(maxWidth: .infinity).padding(.top, 8)
                    }
                    Text(address ?? problem ?? "Getting your address…")
                        .font(.system(size: 15, weight: .bold, design: .monospaced))
                        .foregroundColor(problem != nil && address == nil ? Theme.bad : Theme.gold)
                        .multilineTextAlignment(.center).frame(maxWidth: .infinity)
                        .textSelection(.enabled)
                    TextField("Ask for an amount (optional)", text: $amountText).keyboardType(.decimalPad).dbncField()
                }
                HStack(spacing: 12) {
                    GoldButton(copied ? "Copied" : "Copy") {
                        UIPasteboard.general.string = address
                        copied = true
                    }
                    if let address {
                        ShareLink(item: shareText(address)) {
                            Text("Share").font(Theme.serif(17, bold: true)).frame(maxWidth: .infinity).padding(.vertical, 13)
                                .foregroundColor(Theme.gold).background(Theme.panel)
                                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Theme.gold, lineWidth: 1.5))
                                .clipShape(RoundedRectangle(cornerRadius: 12))
                        }
                    }
                    GoldButton("New", filled: false) { load(forceNew: true) }
                }
            }
            .padding(20)
        }
        .dbncScreen()
        .navigationTitle("Receive DBNC")
        .task { load(forceNew: false) }
    }

    private func shareText(_ a: String) -> String {
        if let s = Amount.parse(amountText), s > 0 { return "My Dabn Coin (DBNC) address: \(a)\nAmount: \(Amount.string(s)) DBNC" }
        return "My Dabn Coin (DBNC) address: \(a)"
    }

    private func load(forceNew: Bool) {
        copied = false
        Task {
            do {
                address = try await Node.shared.receiveAddress(forceNew: forceNew)
                problem = nil
            } catch {
                problem = "Couldn't get an address yet: \(friendly(error))"
            }
        }
    }
}

struct SendView: View {
    @EnvironmentObject var model: WalletModel
    let initialAddress: String?
    let initialAmount: String?
    @State private var to = ""
    @State private var amountText = ""
    @State private var sendAll = false
    @State private var scanning = false
    @State private var picking = false
    @State private var busy = false
    @State private var problem: String?
    @State private var confirm: (address: String, sats: Int64, fee: Int64)?
    @State private var showConfirm = false
    @State private var sendingProblem: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Panel("Send DBNC") {
                    Text(model.trusted >= 0 ? "Available: \(Amount.string(model.trusted)) DBNC" : "Available: checking…")
                        .font(Theme.serif(14)).foregroundColor(Theme.muted)
                    Text("To").font(Theme.serif(15)).foregroundColor(Theme.muted).padding(.top, 8)
                    TextField("dbnc1q…", text: $to).font(.system(size: 15, design: .monospaced)).dbncField()
                    if let note = toNote { Text(note.0).font(Theme.serif(13)).foregroundColor(note.1) }
                    HStack(spacing: 10) {
                        small("Scan QR") { scanning = true }
                        small("Address book") { picking = true }
                        small("Paste") { if let s = UIPasteboard.general.string { fill(s) } }
                    }
                    Text("Amount (DBNC)").font(Theme.serif(15)).foregroundColor(Theme.muted).padding(.top, 8)
                    HStack(spacing: 10) {
                        TextField("0.0", text: $amountText).keyboardType(.decimalPad).dbncField()
                            .onChange(of: amountText) { v in
                                if sendAll && Amount.parse(v) != model.trusted { sendAll = false }
                            }
                        small("All") {
                            guard model.trusted > 0 else { problem = "There's nothing available to send yet."; return }
                            amountText = Amount.string(model.trusted)
                            sendAll = true
                        }
                        .frame(width: 70)
                    }
                    Text(sendAll ? "Sending everything: the network fee comes out of the amount." : "Network fee: about 0.000003 DBNC")
                        .font(Theme.serif(13)).foregroundColor(Theme.muted)
                    if let problem { Text(problem).font(Theme.serif(14)).foregroundColor(Theme.bad) }
                    if let sendingProblem { Text("The payment was not sent: \(sendingProblem)").font(Theme.serif(14)).foregroundColor(Theme.bad) }
                }
                GoldButton(busy ? "Checking…" : "Review payment") { review() }.disabled(busy)
            }
            .padding(20)
        }
        .dbncScreen()
        .navigationTitle("Send DBNC")
        .onAppear {
            if let initialAddress, to.isEmpty { fill(initialAddress) }
            if let initialAmount, amountText.isEmpty { amountText = initialAmount }
        }
        .fullScreenCover(isPresented: $scanning) { ScannerView { fill($0) } }
        .sheet(isPresented: $picking) {
            NavigationStack { ContactsView(picking: { c in to = c.address; picking = false }) }
        }
        .alert(confirmTitle, isPresented: $showConfirm, presenting: confirm) { c in
            Button("Cancel", role: .cancel) {}
            Button("Send") {
                model.approve("Approve payment") { send(c.address, c.sats) }
            }
        } message: { c in
            Text(confirmMessage(c))
        }
    }

    private var toNote: (String, Color)? {
        let a = to.trimmingCharacters(in: .whitespacesAndNewlines)
        if a.isEmpty { return nil }
        if let name = Contacts.name(for: a) { return ("✓ \(name)", Theme.good) }
        if a.hasPrefix("dbnc1") && a.count >= 42 { return ("DBNC address", Theme.muted) }
        if a.count > 5 && !a.hasPrefix("dbnc") && !a.hasPrefix("d") && !a.hasPrefix("b") { return ("This doesn't look like a DBNC address.", Theme.bad) }
        return nil
    }

    private var confirmTitle: String {
        guard let c = confirm else { return "Send?" }
        return "Send \(Amount.string(sendAll ? c.sats - c.fee : c.sats)) DBNC?"
    }

    private func confirmMessage(_ c: (address: String, sats: Int64, fee: Int64)) -> String {
        let name = Contacts.name(for: c.address)
        let receives = sendAll ? c.sats - c.fee : c.sats
        let total = sendAll ? c.sats : c.sats + c.fee
        return "To: " + (name.map { "\($0)\n" } ?? "") + c.address + "\n\n"
            + "They receive: \(Amount.string(receives)) DBNC\n"
            + "Network fee: \(Amount.string(c.fee)) DBNC\n"
            + "Total from your wallet: \(Amount.string(total)) DBNC\n\n"
            + "Payments can't be undone. Check the address."
    }

    private func small(_ title: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title).font(Theme.serif(14, bold: true)).frame(maxWidth: .infinity).padding(.vertical, 9)
                .foregroundColor(Theme.gold).background(Theme.panel)
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Theme.gold, lineWidth: 1.2))
                .clipShape(RoundedRectangle(cornerRadius: 10))
        }
        .buttonStyle(.plain)
    }

    private func fill(_ text: String) {
        let p = parsePaymentText(text)
        to = p.address
        if let a = p.amount, let s = Amount.parse(a), s > 0 {
            sendAll = false
            amountText = Amount.string(s)
        }
    }

    private func review() {
        problem = nil
        sendingProblem = nil
        let address = parsePaymentText(to).address
        guard !address.isEmpty else { problem = "Enter the address to send to."; return }
        guard let sats = Amount.parse(amountText), sats > 0 else { problem = "Enter an amount, like 1.5"; return }
        if model.trusted >= 0 && sats > model.trusted {
            problem = "That's more than you have available (\(Amount.string(model.trusted)) DBNC)."
            return
        }
        busy = true
        Task {
            defer { busy = false }
            do {
                try await Node.shared.ensureLoaded()
                let check = try await Node.shared.rpc("validateaddress", [address]) as? [String: Any]
                guard (check?["isvalid"] as? Bool) == true else {
                    problem = "That isn't a valid DBNC address. Check it and try again."
                    return
                }
                let fee = try await Node.shared.previewFee(to: address, sats: sats, sendAll: sendAll)
                confirm = (address, sats, fee)
                showConfirm = true
            } catch {
                problem = friendly(error)
            }
        }
    }

    private func send(_ address: String, _ sats: Int64) {
        busy = true
        let all = sendAll
        Task {
            defer { busy = false }
            do {
                let txid = try await Node.shared.send(to: address, sats: sats, sendAll: all)
                model.path.removeLast()
                model.path.append(.sent(txid: txid, address: address, sats: sats))
                await model.poll()
            } catch {
                sendingProblem = friendly(error)
            }
        }
    }
}

struct SentView: View {
    @EnvironmentObject var model: WalletModel
    let txid: String
    let address: String
    let sats: Int64
    @State private var saving = false
    @State private var saved = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Panel("Payment sent") {
                    Text("\(Amount.string(sats)) DBNC is on its way to \(Contacts.name(for: address) ?? shortAddress(address)). It counts as done once it's in a block, usually within a few minutes.")
                        .font(Theme.serif(15)).foregroundColor(Theme.text)
                    Text(txid).font(.system(size: 12, design: .monospaced)).foregroundColor(Theme.muted).textSelection(.enabled).padding(.top, 6)
                }
                GoldButton("Open in explorer", filled: false) { openExplorer("#/tx/\(txid)") }
                if Contacts.name(for: address) == nil && !saved {
                    GoldButton("Save address to address book", filled: false) { saving = true }
                }
                GoldButton("Done") { model.path = [] }
            }
            .padding(20)
        }
        .dbncScreen()
        .navigationTitle("Send DBNC")
        .navigationBarBackButtonHidden(true)
        .sheet(isPresented: $saving) {
            ContactEditor(contact: Contact(name: "", address: address)) { saved = true }
        }
    }
}
