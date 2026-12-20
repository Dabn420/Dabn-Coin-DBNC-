import SwiftUI
import UIKit

/// The address book. With `picking`, tapping a name hands its address back (from Send).
struct ContactsView: View {
    var picking: ((Contact) -> Void)?
    @State private var list = Contacts.all
    @State private var editing: Contact?

    var body: some View {
        List {
            if list.isEmpty {
                Text("No saved addresses yet. Add people you send DBNC to often.")
                    .font(Theme.serif(15)).foregroundColor(Theme.muted)
                    .listRowBackground(Theme.panel)
            }
            ForEach(list) { c in
                Button {
                    if let picking { picking(c) } else { editing = c }
                } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(c.name).font(Theme.serif(16, bold: true)).foregroundColor(Theme.bright)
                        Text(c.address).font(.system(size: 12, design: .monospaced)).foregroundColor(Theme.muted)
                    }
                }
                .listRowBackground(Theme.panel)
            }
            .onDelete { idx in
                for i in idx { Contacts.remove(address: list[i].address) }
                list = Contacts.all
            }
        }
        .scrollContentBackground(.hidden)
        .background(Theme.bg.ignoresSafeArea())
        .navigationTitle(picking == nil ? "Address book" : "Pick an address")
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button("Add") { editing = Contact(name: "", address: "") }
            }
        }
        .sheet(item: $editing, onDismiss: { list = Contacts.all }) { c in
            ContactEditor(contact: c) { list = Contacts.all }
        }
    }
}

struct ContactEditor: View {
    @State var contact: Contact
    var saved: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var scanning = false
    @State private var problem: String?
    private let original: String

    init(contact: Contact, saved: @escaping () -> Void) {
        _contact = State(initialValue: contact)
        self.saved = saved
        original = contact.address
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Name").font(Theme.serif(15)).foregroundColor(Theme.muted)
                    TextField("e.g. Emily", text: $contact.name).dbncField()
                    Text("DBNC address").font(Theme.serif(15)).foregroundColor(Theme.muted).padding(.top, 6)
                    TextField("dbnc1q…", text: $contact.address).font(.system(size: 15, design: .monospaced)).dbncField()
                    HStack(spacing: 12) {
                        GoldButton("Scan QR", filled: false) { scanning = true }
                        GoldButton("Paste", filled: false) {
                            if let s = UIPasteboard.general.string { contact.address = parsePaymentText(s).address }
                        }
                    }
                    if let problem { Text(problem).font(Theme.serif(14)).foregroundColor(Theme.bad) }
                    GoldButton("Save") { save() }.padding(.top, 8)
                    if !original.isEmpty {
                        GoldButton("Delete", filled: false) {
                            Contacts.remove(address: original)
                            saved()
                            dismiss()
                        }
                    }
                }
                .padding(20)
            }
            .background(Theme.bg.ignoresSafeArea())
            .navigationTitle(original.isEmpty ? "New address" : "Edit address")
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } } }
            .fullScreenCover(isPresented: $scanning) { ScannerView { contact.address = parsePaymentText($0).address } }
        }
        .preferredColorScheme(.dark)
    }

    private func save() {
        let name = contact.name.trimmingCharacters(in: .whitespacesAndNewlines)
        let address = parsePaymentText(contact.address).address
        guard !name.isEmpty else { problem = "Give the address a name."; return }
        guard address.hasPrefix("dbnc1") || address.hasPrefix("rdbnc1"), address.count >= 42 else {
            problem = "That doesn't look like a DBNC address (dbnc1q…)."
            return
        }
        if !original.isEmpty && original != address { Contacts.remove(address: original) }
        Contacts.put(name: name, address: address)
        saved()
        dismiss()
    }
}

struct SettingsView: View {
    @EnvironmentObject var model: WalletModel
    @State private var biometrics = Pin.biometrics
    @State private var nodesText = Node.extraNodes.joined(separator: "\n")
    @State private var nodesNote: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Panel("Recovery words") {
                    Text("Your 12 words are the only backup of this wallet. Keep them on paper, somewhere safe.")
                        .font(Theme.serif(14)).foregroundColor(Theme.text)
                    GoldButton("Show my 12 words", filled: false) {
                        model.approve("Show recovery words") { model.path.append(.phrase) }
                    }
                }
                Panel("Security") {
                    if Pin.biometricsAvailable {
                        Toggle("Unlock with \(Pin.biometricsName)", isOn: $biometrics)
                            .font(Theme.serif(16)).foregroundColor(Theme.bright)
                            .onChange(of: biometrics) { on in
                                if on {
                                    Task {
                                        if await Pin.askBiometrics(reason: "Turn on \(Pin.biometricsName) for DBNC Wallet") { Pin.biometrics = true }
                                        else { biometrics = false }
                                    }
                                } else {
                                    Pin.biometrics = false
                                }
                            }
                    } else {
                        Text("Face ID isn't set up on this iPhone. The wallet uses your PIN.").font(Theme.serif(14)).foregroundColor(Theme.muted)
                    }
                    Text("The wallet locks itself a minute after you leave it.").font(Theme.serif(13)).foregroundColor(Theme.muted)
                }
                Panel("Network") {
                    row("Network", Node.shared.network == .main ? "Main network" : "Test network (regtest)")
                    row("Blocks", model.blocks > 0 ? "\(model.blocks)" : "–")
                    row("Connections", model.peers >= 0 ? "\(model.peers)" : "–")
                    Text(model.syncText).font(Theme.serif(13)).foregroundColor(model.upToDate ? Theme.good : Theme.muted)
                    Text("Extra nodes: at home, the wallet may not reach the public DBNC nodes through your own internet address. Add the Wi-Fi address of each DBNC Node phone, one per line, like 10.0.0.44:24200.")
                        .font(Theme.serif(13)).foregroundColor(Theme.text).padding(.top, 6)
                    TextEditor(text: $nodesText)
                        .font(.system(size: 15, design: .monospaced))
                        .frame(minHeight: 90)
                        .scrollContentBackground(.hidden)
                        .dbncField()
                    if let nodesNote { Text(nodesNote).font(Theme.serif(13)).foregroundColor(nodesNote.hasPrefix("Saved") ? Theme.good : Theme.bad) }
                    GoldButton("Save extra nodes", filled: false) { saveNodes() }
                }
                Panel("Block explorer") {
                    Text("See every DBNC block, payment and address on the web.").font(Theme.serif(14)).foregroundColor(Theme.text)
                    GoldButton("Open the explorer", filled: false) { openExplorer("") }
                }
                Panel("About") {
                    Text("DBNC Wallet v\(appVersion) for iPhone · Dabns Domain\n\nYour coins are kept on this phone by the wallet's own DBNC node. iPhones pause apps in the background, so the wallet catches up with the network each time you open it.")
                        .font(Theme.serif(13)).foregroundColor(Theme.muted)
                }
            }
            .padding(20)
        }
        .dbncScreen()
        .navigationTitle("Settings")
    }

    private func row(_ k: String, _ v: String) -> some View {
        HStack { Text(k).foregroundColor(Theme.muted); Spacer(); Text(v).foregroundColor(Theme.bright) }.font(Theme.serif(15))
    }

    private func saveNodes() {
        switch Node.parseExtraNodes(nodesText) {
        case .failure(let e):
            nodesNote = e.message
        case .success(let nodes):
            Node.extraNodes = nodes
            nodesText = nodes.joined(separator: "\n")
            nodesNote = "Saved."
            // Connect to them now as well; they're used from the start next time.
            Task {
                for n in nodes { _ = try? await Node.shared.rpc("addnode", [n, "add"]) }
            }
        }
    }
}
