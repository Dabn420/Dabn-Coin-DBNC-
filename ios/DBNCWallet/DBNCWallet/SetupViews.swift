import SwiftUI

/// Picks the screen for where the wallet is: setting up, locked, or open.
struct RootView: View {
    @EnvironmentObject var model: WalletModel
    @Environment(\.scenePhase) private var phase

    var body: some View {
        ZStack {
            Theme.bg.ignoresSafeArea()
            switch model.stage {
            case .welcome: WelcomeView()
            case .showPhrase(let words): PhraseView(words: words, setup: true)
            case .quiz(let words): QuizView(words: words)
            case .restore: RestoreView()
            case .newPin(let words, let restoring): NewPinView(words: words, restoring: restoring)
            case .creating: CreatingView()
            case .locked: LockView()
            case .home: HomeView()
            }
            // Hide balances and the recovery phrase in the app switcher.
            if phase != .active {
                Theme.bg.ignoresSafeArea()
                Image("Coin").resizable().frame(width: 96, height: 96)
            }
        }
        .preferredColorScheme(.dark)
        .tint(Theme.gold)
        .sheet(item: $model.approval) { a in
            PinSheet(reason: a.reason) { ok in
                model.approval = nil
                a.done(ok)
            }
        }
        .onAppear { model.startPolling() }
    }
}

struct WelcomeView: View {
    @EnvironmentObject var model: WalletModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel("Welcome") {
                    Text("Hold, send and receive Dabn Coin (DBNC).\n\nThis wallet runs its own DBNC node on your iPhone, so there's no account and no server: your coins are kept on this phone, protected by a PIN and 12 recovery words that only you have.")
                        .font(Theme.serif(16)).foregroundColor(Theme.text)
                }
                GoldButton("Create a new wallet") { model.stage = .showPhrase(Seed.generate()) }
                GoldButton("I already have 12 words", filled: false) { model.stage = .restore }
            }
            .padding(20)
        }
        .dbncScreen()
    }
}

/// The 12 words, during setup (with a check afterwards) or from Settings.
struct PhraseView: View {
    @EnvironmentObject var model: WalletModel
    let words: [String]
    var setup: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                if setup { Header() }
                Panel("Your 12 recovery words") {
                    Text("Write them on paper, in this order. They are the only way to get your coins back if this phone is lost, broken or reset. Anyone who sees them can take your coins: never type them into a website or share a photo of them.")
                        .font(Theme.serif(15)).foregroundColor(Theme.text)
                    LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                        ForEach(Array(words.enumerated()), id: \.offset) { i, w in
                            HStack(spacing: 8) {
                                Text("\(i + 1).").font(Theme.serif(15)).foregroundColor(Theme.muted).frame(width: 30, alignment: .trailing)
                                Text(w).font(.system(size: 18, weight: .bold, design: .monospaced)).foregroundColor(Theme.gold)
                                Spacer()
                            }
                            .padding(.vertical, 8).padding(.horizontal, 6)
                            .background(Theme.field)
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                    }
                    .padding(.top, 6)
                }
                if setup {
                    GoldButton("I wrote them down") { model.stage = .quiz(words) }
                    GoldButton("Back", filled: false) { model.stage = .welcome }
                }
            }
            .padding(20)
        }
        .dbncScreen()
    }
}

struct QuizView: View {
    @EnvironmentObject var model: WalletModel
    let words: [String]
    @State private var asked: [Int] = []
    @State private var answers: [String] = ["", "", ""]
    @State private var problem: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel("Check your paper") {
                    Text("Type these words from your paper, to make sure it's right.").font(Theme.serif(15)).foregroundColor(Theme.text)
                    ForEach(Array(asked.enumerated()), id: \.offset) { k, i in
                        Text("Word #\(i + 1)").font(Theme.serif(15)).foregroundColor(Theme.muted).padding(.top, 6)
                        TextField("", text: $answers[k]).dbncField()
                    }
                    if let problem { Text(problem).font(Theme.serif(14)).foregroundColor(Theme.bad) }
                }
                GoldButton("Continue") {
                    let ok = asked.enumerated().allSatisfy { k, i in
                        answers[k].trimmingCharacters(in: .whitespaces).lowercased() == words[i]
                    }
                    if ok { model.stage = .newPin(words, restoring: false) }
                    else { problem = "That doesn't match. Look at your paper again, or go back to the words." }
                }
                GoldButton("Show the words again", filled: false) { model.stage = .showPhrase(words) }
            }
            .padding(20)
        }
        .dbncScreen()
        .onAppear {
            if asked.isEmpty { asked = Array(Array(0..<words.count).shuffled().prefix(3)).sorted() }
        }
    }
}

struct RestoreView: View {
    @EnvironmentObject var model: WalletModel
    @State private var text = ""
    @State private var problem: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel("Restore your wallet") {
                    Text("Type the words from your paper, in order, with spaces between them. The wallet finds your coins by looking through the DBNC chain, which can take a while.")
                        .font(Theme.serif(15)).foregroundColor(Theme.text)
                    TextEditor(text: $text)
                        .frame(minHeight: 130)
                        .scrollContentBackground(.hidden)
                        .dbncField()
                    if let problem { Text(problem).font(Theme.serif(14)).foregroundColor(Theme.bad) }
                }
                GoldButton("Continue") {
                    let w = Seed.words(text)
                    if let p = Seed.check(w) { problem = p } else { model.stage = .newPin(w, restoring: true) }
                }
                GoldButton("Back", filled: false) { model.stage = .welcome }
            }
            .padding(20)
        }
        .dbncScreen()
    }
}

/// Choosing the PIN (and Face ID), then setting up the wallet.
struct NewPinView: View {
    @EnvironmentObject var model: WalletModel
    let words: [String]
    let restoring: Bool
    @State private var first: String?
    @State private var problem: String?
    @State private var useBiometrics = Pin.biometricsAvailable

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel(first == nil ? "Choose a PIN" : "Enter the PIN again") {
                    Text("4 to 8 digits. You'll use it to open the wallet and to approve payments.")
                        .font(Theme.serif(15)).foregroundColor(Theme.text)
                    PinPad(problem: problem) { pin in
                        if let f = first {
                            if f == pin {
                                do {
                                    try Pin.set(pin)
                                    Pin.biometrics = useBiometrics && Pin.biometricsAvailable
                                    model.create(words, restoring: restoring)
                                } catch {
                                    problem = error.localizedDescription
                                }
                            } else {
                                first = nil
                                problem = "The two PINs were different. Start again."
                            }
                        } else if let p = Pin.problem(pin) {
                            problem = p
                        } else {
                            first = pin
                            problem = nil
                        }
                    }
                    if Pin.biometricsAvailable {
                        Toggle("Unlock with \(Pin.biometricsName)", isOn: $useBiometrics)
                            .font(Theme.serif(16)).foregroundColor(Theme.bright).padding(.top, 6)
                    }
                }
            }
            .padding(20)
        }
        .dbncScreen()
    }
}

struct CreatingView: View {
    @EnvironmentObject var model: WalletModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel("Setting up your wallet") {
                    if let problem = model.createProblem {
                        Text(problem).font(Theme.serif(15)).foregroundColor(Theme.bad)
                    } else {
                        HStack(spacing: 12) {
                            ProgressView().tint(Theme.gold)
                            Text(model.createStatus).font(Theme.serif(15)).foregroundColor(Theme.text)
                        }
                        Text(model.syncText).font(Theme.serif(13)).foregroundColor(Theme.muted)
                    }
                }
                if model.createProblem != nil, case .creating(let words, let restoring) = model.stage {
                    GoldButton("Try again") { model.create(words, restoring: restoring) }
                }
            }
            .padding(20)
        }
        .dbncScreen()
    }
}

struct LockView: View {
    @EnvironmentObject var model: WalletModel
    @State private var problem: String?
    @State private var checking = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Header()
                Panel("Enter your PIN") {
                    PinPad(problem: problem, busy: checking) { pin in unlock(pin) }
                    if Pin.biometrics {
                        GoldButton("Use \(Pin.biometricsName)", filled: false) { biometrics() }.padding(.top, 6)
                    }
                }
            }
            .padding(20)
        }
        .dbncScreen()
        .onAppear { if Pin.biometrics { biometrics() } }
    }

    private func biometrics() {
        Task {
            if await Pin.askBiometrics(reason: "Open DBNC Wallet") { model.stage = .home }
        }
    }

    private func unlock(_ pin: String) {
        checking = true
        Task.detached {
            let ok = Pin.check(pin)
            let wait = Pin.waitSeconds
            await MainActor.run {
                checking = false
                if ok {
                    model.stage = .home
                } else if wait > 0 {
                    problem = "Wrong PIN. Try again in \(Int(wait.rounded(.up))) seconds."
                } else {
                    problem = "Wrong PIN."
                }
            }
        }
    }
}

/// Approving a payment or showing the recovery words with the PIN.
struct PinSheet: View {
    let reason: String
    let done: (Bool) -> Void
    @State private var problem: String?
    @State private var checking = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(reason).font(Theme.serif(21, bold: true)).foregroundColor(Theme.gold)
            Text("Enter your PIN.").font(Theme.serif(15)).foregroundColor(Theme.text)
            PinPad(problem: problem, busy: checking) { pin in
                checking = true
                Task.detached {
                    let ok = Pin.check(pin)
                    let wait = Pin.waitSeconds
                    await MainActor.run {
                        checking = false
                        if ok { done(true) } else { problem = wait > 0 ? "Wrong PIN. Try again in \(Int(wait.rounded(.up))) seconds." : "Wrong PIN." }
                    }
                }
            }
            GoldButton("Cancel", filled: false) { done(false) }
            Spacer()
        }
        .padding(22)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .background(Theme.bg.ignoresSafeArea())
        .preferredColorScheme(.dark)
    }
}

/// Dots and a number pad. Calls `entered` when OK is pressed.
struct PinPad: View {
    var problem: String?
    var busy = false
    var entered: (String) -> Void
    @State private var pin = ""

    var body: some View {
        VStack(spacing: 14) {
            Text(pin.isEmpty ? " " : String(repeating: "●", count: pin.count))
                .font(.system(size: 30)).foregroundColor(Theme.gold)
                .frame(maxWidth: .infinity)
            if let problem {
                Text(problem).font(Theme.serif(14)).foregroundColor(Theme.bad).frame(maxWidth: .infinity)
            }
            let rows = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"], ["⌫", "0", "OK"]]
            ForEach(rows, id: \.self) { row in
                HStack(spacing: 12) {
                    ForEach(row, id: \.self) { key in
                        Button {
                            press(key)
                        } label: {
                            Text(key)
                                .font(Theme.serif(key == "OK" ? 19 : 24, bold: true))
                                .frame(maxWidth: .infinity, minHeight: 56)
                                .foregroundColor(key == "OK" ? Theme.bg : Theme.bright)
                                .background(key == "OK" ? Theme.gold : Theme.field)
                                .clipShape(RoundedRectangle(cornerRadius: 12))
                        }
                        .buttonStyle(.plain)
                        .disabled(busy)
                    }
                }
            }
        }
        .opacity(busy ? 0.6 : 1)
    }

    private func press(_ key: String) {
        switch key {
        case "⌫": if !pin.isEmpty { pin.removeLast() }
        case "OK":
            guard !pin.isEmpty else { return }
            let p = pin
            pin = ""
            entered(p)
        default: if pin.count < 8 { pin.append(key) }
        }
    }
}
