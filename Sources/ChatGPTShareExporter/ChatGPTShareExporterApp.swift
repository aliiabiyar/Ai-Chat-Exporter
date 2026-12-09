import AppKit
import Combine
import SwiftUI
import UniformTypeIdentifiers
import WebKit

@main
struct ChatGPTShareExporterApp: App {
    var body: some Scene {
        WindowGroup {
            ExporterView()
                .preferredColorScheme(.dark)
                .frame(minWidth: 760, minHeight: 560)
        }
        .windowStyle(.titleBar)
        .windowToolbarStyle(.unified)
        .defaultSize(width: 900, height: 650)
    }
}

private enum Palette {
    static let canvas = Color(red: 0.055, green: 0.067, blue: 0.09)
    static let sidebar = Color(red: 0.075, green: 0.086, blue: 0.115)
    static let surface = Color(red: 0.095, green: 0.11, blue: 0.145)
    static let raised = Color(red: 0.125, green: 0.14, blue: 0.18)
    static let line = Color.white.opacity(0.08)
    static let muted = Color(red: 0.60, green: 0.64, blue: 0.72)
    static let accent = Color(red: 0.55, green: 0.48, blue: 0.98)
    static let cyan = Color(red: 0.35, green: 0.82, blue: 0.89)
}

private enum SidebarTab: Equatable {
    case export
    case donate
}

private enum DonationNetwork: String, CaseIterable, Identifiable {
    case usdtTrc20 = "USDT (TRC20)"
    case usdtBep20 = "USDT (BEP20)"
    case tron = "Tron"
    case btc = "BTC (BTC)"

    var id: String { rawValue }

    var qrResourceName: String {
        switch self {
        case .usdtTrc20: "qr_usdt_trc20"
        case .usdtBep20: "qr_usdt_bep20"
        case .tron: "qr_tron"
        case .btc: "qr_btc"
        }
    }

    var address: String {
        switch self {
        case .usdtTrc20: "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx"
        case .usdtBep20: "0xaA2569c66Dc36eED20B6bc4e96912194a0829639"
        case .tron: "TNF5Jaq5DQDCN5UaAXZkgzAdD6DMh8JaLx"
        case .btc: "bc1q46gca262eu24wg7frym0ush4su0xpf85rk24yg"
        }
    }

    var accentColor: Color {
        switch self {
        case .usdtTrc20: Color(red: 0.15, green: 0.78, blue: 0.58)
        case .usdtBep20: Color(red: 0.95, green: 0.73, blue: 0.18)
        case .tron: Color(red: 0.92, green: 0.25, blue: 0.30)
        case .btc: Color(red: 0.97, green: 0.58, blue: 0.10)
        }
    }
}

private enum ExportService: String, CaseIterable, Identifiable, Equatable {
    case chatgpt = "ChatGPT / Codex"
    case claude = "Claude"
    case gemini = "Gemini"
    var id: String { rawValue }
    var symbol: String { self == .claude ? "sparkle" : (self == .gemini ? "star.circle" : "bubble.left.and.bubble.right") }
    var logoName: String {
        switch self {
        case .chatgpt: "logo_chatgpt"
        case .claude: "logo_claude"
        case .gemini: "logo_gemini"
        }
    }
    var subtitle: String {
        switch self {
        case .chatgpt: "chatgpt.com/share or chatgpt.com/s/cx_…"
        case .claude: "claude.ai/share"
        case .gemini: "share.gemini.google"
        }
    }
    var placeholder: String {
        switch self {
        case .chatgpt: "https://chatgpt.com/share/…"
        case .claude: "https://claude.ai/share/…"
        case .gemini: "https://share.gemini.google/…"
        }
    }
}

private struct InstallProgress: Decodable {
    let kind: String
    var label: String?
    var downloaded: Int64?
    var total: Int64?
    var speed: Int64?
    var eta: Int?
    var estimated: Bool?
}

@MainActor
private final class ClaudeWebKitExporter: NSObject, WKNavigationDelegate {
    private var webView: WKWebView?
    private var shareId: String = ""
    private var completion: ((Result<[String: Any], Error>) -> Void)?
    private var timeoutWorkItem: DispatchWorkItem?

    func fetch(shareId: String, completion: @escaping (Result<[String: Any], Error>) -> Void) {
        self.shareId = shareId
        self.completion = completion

        let config = WKWebViewConfiguration()
        let wv = WKWebView(frame: .zero, configuration: config)
        wv.customUserAgent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
        self.webView = wv
        wv.navigationDelegate = self

        guard let url = URL(string: "https://claude.ai/share/\(shareId)") else {
            completion(.failure(NSError(domain: "ClaudeExporter", code: 1, userInfo: [NSLocalizedDescriptionKey: "Invalid Claude share URL."])))
            return
        }

        let timeout = DispatchWorkItem { [weak self] in
            guard let self, let comp = self.completion else { return }
            self.completion = nil
            self.webView?.navigationDelegate = nil
            self.webView = nil
            comp(.failure(NSError(domain: "ClaudeExporter", code: 2, userInfo: [NSLocalizedDescriptionKey: "Claude share fetch timed out. Check your internet connection."])))
        }
        self.timeoutWorkItem = timeout
        DispatchQueue.main.asyncAfter(deadline: .now() + 25.0, execute: timeout)

        wv.load(URLRequest(url: url))
    }

    nonisolated func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
            guard let self else { return }
            let js = "try { let res = await fetch('/api/chat_snapshots/' + shareId); let data = await res.json(); return JSON.stringify(data); } catch (e) { return JSON.stringify({error: e.toString()}); }"
            webView.callAsyncJavaScript(js, arguments: ["shareId": self.shareId], in: nil, in: .page) { [weak self] result in
                guard let self else { return }
                self.timeoutWorkItem?.cancel()
                guard let comp = self.completion else { return }
                self.completion = nil
                self.webView?.navigationDelegate = nil
                self.webView = nil

                switch result {
                case .success(let val):
                    guard let jsonStr = val as? String,
                          let data = jsonStr.data(using: .utf8),
                          let dict = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                        comp(.failure(NSError(domain: "ClaudeExporter", code: 3, userInfo: [NSLocalizedDescriptionKey: "Unexpected response format from Claude."])))
                        return
                    }
                    if let err = dict["error"] as? String {
                        comp(.failure(NSError(domain: "ClaudeExporter", code: 4, userInfo: [NSLocalizedDescriptionKey: "Claude error: \(err)"])))
                        return
                    }
                    comp(.success(dict))
                case .failure(let err):
                    comp(.failure(err))
                }
            }
        }
    }
}

@MainActor
private final class ExporterModel: ObservableObject {
    @Published var service: ExportService = .chatgpt
    @Published var shareLink = ""
    @Published var outputPath = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Documents/AI Chat Exporter/exported chats").path
    @Published var isExporting = false
    @Published var status = "Paste a public share link to get started."
    @Published var isError = false
    @Published var showError = false
    @Published var installProgress: InstallProgress?
    @Published var activeTab: SidebarTab = .export
    @Published var selectedNetwork: DonationNetwork = .usdtTrc20
    @Published var copiedAddress = false

    private var claudeExporter: ClaudeWebKitExporter?

    func export() {
        let link = shareLink.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !link.isEmpty else {
            status = "Add a share link before exporting."
            isError = true
            return
        }
        guard !outputPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            status = "Choose where to save the transcript."
            isError = true
            return
        }

        // Auto-detect service from link
        let low = link.lowercased()
        if low.contains("claude.ai/share/") {
            service = .claude
        } else if low.contains("share.gemini.google/") || low.contains("gemini.google.com/share/") || low.contains("g.co/gemini/share/") {
            service = .gemini
        } else if low.contains("chatgpt.com/") || low.contains("chat.chatgpt.com/") || low.contains("cx_") {
            service = .chatgpt
        }

        if service == .claude {
            runClaudeExport(link: link)
            return
        }

        guard let core = Bundle.main.url(forResource: "ExporterCore", withExtension: nil) else {
            status = "The export engine is missing. Rebuild the app with build_macos.command."
            isError = true
            showError = true
            return
        }
        runExport(core: core, link: link)
    }

    func chooseOutput() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.directoryURL = URL(fileURLWithPath: outputPath)
        panel.title = "Choose where to save transcripts"
        if panel.runModal() == .OK, let url = panel.url { outputPath = url.path }
    }

    private func runClaudeExport(link: String) {
        let pattern = "([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
        guard let regex = try? NSRegularExpression(pattern: pattern),
              let match = regex.firstMatch(in: link, range: NSRange(link.startIndex..., in: link)),
              let range = Range(match.range(at: 1), in: link) else {
            status = "Invalid Claude share URL. Expected format: https://claude.ai/share/<uuid>"
            isError = true
            showError = true
            return
        }
        let shareId = String(link[range]).lowercased()

        isExporting = true
        isError = false
        installProgress = nil
        status = "Connecting to Claude via system WebKit…"
        let destination = outputPath

        let exporter = ClaudeWebKitExporter()
        self.claudeExporter = exporter
        exporter.fetch(shareId: shareId) { [weak self] result in
            guard let self else { return }
            self.claudeExporter = nil
            self.isExporting = false

            switch result {
            case .success(let snapshot):
                let transcript = self.renderClaudeTranscript(snapshot: snapshot, sourceUrl: "https://claude.ai/share/\(shareId)")
                do {
                    var destURL = URL(fileURLWithPath: destination)
                    var isDir: ObjCBool = false
                    let existsAsDir = FileManager.default.fileExists(atPath: destURL.path, isDirectory: &isDir) && isDir.boolValue
                    if existsAsDir || destURL.pathExtension.lowercased() != "txt" || destURL.lastPathComponent.lowercased() == "conversation.txt" {
                        let rawTitle = ((snapshot["snapshot_name"] as? String) ?? (snapshot["title"] as? String) ?? "")
                            .trimmingCharacters(in: .whitespacesAndNewlines)
                        let sanitized = rawTitle
                            .replacingOccurrences(of: "/", with: "-")
                            .replacingOccurrences(of: ":", with: "-")
                            .replacingOccurrences(of: "\\", with: "-")
                            .trimmingCharacters(in: .whitespacesAndNewlines)
                        let fileName = (sanitized.isEmpty ? "claude-conversation" : String(sanitized.prefix(80))) + ".txt"
                        let folderURL = (!existsAsDir && destURL.pathExtension.lowercased() == "txt") ? destURL.deletingLastPathComponent() : destURL
                        destURL = folderURL.appendingPathComponent(fileName)
                    }
                    try FileManager.default.createDirectory(at: destURL.deletingLastPathComponent(), withIntermediateDirectories: true)
                    try transcript.write(to: destURL, atomically: true, encoding: .utf8)
                    let rawMsgs = (snapshot["chat_messages"] as? [[String: Any]]) ?? []
                    self.status = "Export complete: \(rawMsgs.count) messages saved to \(destURL.path)"
                    self.isError = false
                    self.shareLink = ""
                } catch {
                    self.status = "Could not save file: \(error.localizedDescription)"
                    self.isError = true
                    self.showError = true
                }
            case .failure(let error):
                self.status = error.localizedDescription
                self.isError = true
                self.showError = true
            }
        }
    }

    private func renderClaudeTranscript(snapshot: [String: Any], sourceUrl: String) -> String {
        let title = (snapshot["snapshot_name"] as? String) ?? (snapshot["title"] as? String) ?? "Claude Conversation"
        let rawMessages = (snapshot["chat_messages"] as? [[String: Any]]) ?? (snapshot["messages"] as? [[String: Any]]) ?? []
        var lines: [String] = []
        let sep = String(repeating: "=", count: 78)
        lines.append(sep)
        lines.append("Claude Conversation Transcript")
        lines.append(sep)
        lines.append("Title : \(title)")
        lines.append("Source: \(sourceUrl)")
        lines.append("Turns : \(rawMessages.count)")
        lines.append(sep)
        lines.append("")

        for (i, msg) in rawMessages.enumerated() {
            let sender = ((msg["sender"] as? String) ?? (msg["role"] as? String) ?? "").lowercased()
            let label = (sender == "human" || sender == "user") ? "USER" : "Claude"
            var text = (msg["text"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            if text.isEmpty, let content = msg["content"] as? [[String: Any]] {
                var parts: [String] = []
                for b in content {
                    if let t = b["text"] as? String, !t.isEmpty {
                        parts.append(t.trimmingCharacters(in: .whitespacesAndNewlines))
                    }
                }
                text = parts.joined(separator: "\n\n")
            }
            if text.isEmpty { continue }
            let pad = max(0, 60 - label.count)
            lines.append("--- [\(i + 1)] \(label) " + String(repeating: "-", count: pad))
            lines.append(text)
            lines.append("")
        }

        lines.append(sep)
        lines.append("End of transcript")
        lines.append(sep)
        return lines.joined(separator: "\n")
    }

    private func runExport(core: URL, link: String) {
        isExporting = true
        isError = false
        installProgress = nil
        status = "Connecting to the shared conversation…"
        let destination = outputPath

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }
            let process = Process()
            process.executableURL = core
            process.arguments = [link, "--output", destination]
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = pipe

            do {
                try process.run()
                var pending = Data()
                var outputLines: [String] = []
                let reader = pipe.fileHandleForReading

                while true {
                    let chunk = reader.availableData
                    if chunk.isEmpty { break }
                    pending.append(chunk)
                    while let newline = pending.firstIndex(of: 10) {
                        let lineData = pending.prefix(upTo: newline)
                        let line = String(decoding: lineData, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                        self.handleOutputLine(line)
                        if !line.hasPrefix("EXPORT_PROGRESS "), !line.isEmpty {
                            outputLines.append(line)
                            outputLines = Array(outputLines.suffix(80))
                        }
                        pending.removeSubrange(...newline)
                    }
                }
                if !pending.isEmpty {
                    let line = String(decoding: pending, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                    self.handleOutputLine(line)
                    if !line.hasPrefix("EXPORT_PROGRESS "), !line.isEmpty { outputLines.append(line) }
                }
                process.waitUntilExit()

                let result = outputLines.suffix(20).joined(separator: "\n").trimmingCharacters(in: .whitespacesAndNewlines)
                DispatchQueue.main.async { [weak self] in
                    guard let self else { return }
                    self.isExporting = false
                    self.installProgress = nil
                    if process.terminationStatus == 0 {
                        let savedLine = outputLines.first(where: { $0.contains("Saved ") && $0.contains(" to: ") })
                        if let savedLine, let range = savedLine.range(of: " to: ") {
                            let actualPath = String(savedLine[range.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
                            self.status = "Export complete. Saved to \(actualPath)"
                        } else {
                            self.status = "Export complete. Saved to \(destination)"
                        }
                        self.isError = false
                        self.shareLink = ""
                    } else {
                        let msg = result.isEmpty ? "Export process terminated (code \(process.terminationStatus)). Check that the share link is public and active." : result
                        self.status = msg
                        self.isError = true
                        self.showError = true
                    }
                }
            } catch {
                DispatchQueue.main.async {
                    self.isExporting = false
                    self.installProgress = nil
                    self.status = "Could not start the export engine: \(error.localizedDescription)"
                    self.isError = true
                    self.showError = true
                }
            }
        }
    }

    nonisolated private func handleOutputLine(_ line: String) {
        let prefix = "EXPORT_PROGRESS "
        guard line.hasPrefix(prefix),
              let data = String(line.dropFirst(prefix.count)).data(using: .utf8),
              let event = try? JSONDecoder().decode(InstallProgress.self, from: data) else { return }
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            if event.kind == "complete" {
                self.installProgress = nil
            } else {
                self.installProgress = event
            }
        }
    }
}

private struct ExporterView: View {
    @StateObject private var model = ExporterModel()
    @FocusState private var linkFocused: Bool

    var body: some View {
        HStack(spacing: 0) {
            sidebar
            Rectangle().fill(Palette.line).frame(width: 1)
            if model.activeTab == .export {
                mainPanel
            } else {
                donatePanel
            }
        }
        .background(Palette.canvas)
        .onAppear {
            model.service = .chatgpt
            DispatchQueue.main.async { NSApp.keyWindow?.title = "AI Chat Exporter" }
        }
        .alert("Export Notification", isPresented: $model.showError) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(model.status)
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 11) {
                ZStack {
                    RoundedRectangle(cornerRadius: 11).fill(Palette.accent.opacity(0.18))
                    Image(systemName: "arrow.down.doc.fill").font(.system(size: 16, weight: .semibold)).foregroundStyle(Palette.accent)
                }
                .frame(width: 38, height: 38)
                VStack(alignment: .leading, spacing: 2) {
                    Text("AI Chat Exporter").font(.system(size: 14, weight: .semibold))
                    Text("TRANSCRIPTS").font(.system(size: 9, weight: .bold, design: .rounded)).tracking(1.1).foregroundStyle(Palette.muted)
                }
            }
            .padding(.horizontal, 20).padding(.top, 24).padding(.bottom, 38)

            Text("WORKSPACE").font(.system(size: 10, weight: .semibold)).tracking(1.2).foregroundStyle(Palette.muted.opacity(0.8))
                .padding(.horizontal, 20).padding(.bottom, 10)

            VStack(spacing: 6) {
                sidebarButton(
                    title: "Export chat",
                    icon: "square.and.arrow.down.fill",
                    selected: model.activeTab == .export,
                    accent: Palette.accent
                ) {
                    model.activeTab = .export
                }

                sidebarButton(
                    title: "Buy me a coffee",
                    icon: "cup.and.saucer.fill",
                    selected: model.activeTab == .donate,
                    accent: Color(red: 0.97, green: 0.70, blue: 0.28)
                ) {
                    model.activeTab = .donate
                }
            }
            .padding(.horizontal, 12)

            Spacer()

            HStack(spacing: 9) {
                Circle().fill(Palette.cyan).frame(width: 7, height: 7)
                Text("Ready to export").font(.system(size: 11, weight: .medium)).foregroundStyle(Palette.muted)
            }
            .padding(.horizontal, 20).padding(.bottom, 20)
        }
        .frame(width: 220)
        .background(Palette.sidebar)
    }

    private var mainPanel: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Save a conversation").font(.system(size: 27, weight: .semibold, design: .rounded)).tracking(-0.5)
            Text("Turn a public AI chat into a text file.")
                .font(.system(size: 13)).foregroundStyle(Palette.muted).padding(.top, 6)

            VStack(alignment: .leading, spacing: 22) {
                servicePicker

                VStack(alignment: .leading, spacing: 9) {
                    fieldLabel("SHARE LINK", detail: "Paste the public link")
                    TextField(model.service.placeholder, text: $model.shareLink, axis: .vertical)
                        .lineLimit(2...3)
                        .textFieldStyle(.plain)
                        .font(.system(size: 13))
                        .focused($linkFocused)
                        .padding(13)
                        .background(Palette.raised, in: RoundedRectangle(cornerRadius: 9))
                        .overlay(RoundedRectangle(cornerRadius: 9).stroke(linkFocused ? Palette.accent.opacity(0.75) : Palette.line, lineWidth: 1))
                        .disabled(model.isExporting)
                }

                VStack(alignment: .leading, spacing: 9) {
                    fieldLabel("SAVE OUTPUT AS", detail: "Output folder · .txt")
                    HStack(spacing: 8) {
                        Image(systemName: "folder").foregroundStyle(Palette.muted).font(.system(size: 13))
                        TextField("Choose a destination folder", text: $model.outputPath)
                            .textFieldStyle(.plain).font(.system(size: 12, design: .monospaced))
                            .disabled(model.isExporting)
                        Button("Browse…", action: model.chooseOutput)
                            .buttonStyle(.bordered).tint(Palette.accent.opacity(0.8)).disabled(model.isExporting)
                    }
                    .padding(10)
                    .background(Palette.raised, in: RoundedRectangle(cornerRadius: 9))
                    .overlay(RoundedRectangle(cornerRadius: 9).stroke(Palette.line, lineWidth: 1))
                }

                HStack(spacing: 12) {
                    Button(action: model.export) {
                        HStack(spacing: 9) {
                            if model.isExporting { ProgressView().controlSize(.small).tint(.white) }
                            else { Image(systemName: "arrow.down.doc.fill").font(.system(size: 12, weight: .semibold)) }
                            Text(model.isExporting ? "Exporting…" : "Export chat").font(.system(size: 13, weight: .semibold))
                        }
                        .foregroundStyle(.white)
                        .padding(.horizontal, 18).frame(height: 40)
                        .background(Palette.accent, in: RoundedRectangle(cornerRadius: 9))
                    }
                    .buttonStyle(.plain).disabled(model.isExporting)
                    Text("Ready for ChatGPT, Codex, Claude, and Gemini.")
                        .font(.system(size: 11)).foregroundStyle(Palette.muted)
                }

                if let progress = model.installProgress {
                    downloadProgress(progress)
                        .transition(.opacity.combined(with: .move(edge: .top)))
                }
            }
            .padding(20)
            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 14))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(Palette.line, lineWidth: 1))
            .padding(.top, 26)

            HStack(alignment: .top, spacing: 10) {
                Image(systemName: model.isError ? "exclamationmark.circle.fill" : "info.circle.fill")
                    .foregroundStyle(model.isError ? Color.orange : Palette.cyan)
                Text(model.status).foregroundStyle(model.isError ? Color.orange : Palette.muted)
                    .textSelection(.enabled)
                Spacer(minLength: 0)
            }
            .font(.system(size: 12)).padding(.top, 18)

            Spacer(minLength: 20)
        }
        .padding(.horizontal, 34)
        .padding(.top, 34)
        .frame(maxWidth: 760, alignment: .leading)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private func sidebarButton(title: String, icon: String, selected: Bool, accent: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 11) {
                Image(systemName: icon)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(selected ? accent : Palette.muted)
                Text(title)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(selected ? .white : Palette.muted)
                Spacer()
            }
            .padding(.horizontal, 12).padding(.vertical, 10)
            .background(selected ? accent.opacity(0.16) : Color.clear, in: RoundedRectangle(cornerRadius: 9))
            .overlay(alignment: .leading) {
                if selected {
                    RoundedRectangle(cornerRadius: 2).fill(accent).frame(width: 3, height: 20).padding(.leading, 1)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private var donatePanel: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                Image(systemName: "cup.and.saucer.fill")
                    .font(.system(size: 22, weight: .semibold))
                    .foregroundStyle(Color(red: 0.97, green: 0.70, blue: 0.28))
                Text("Buy me a coffee")
                    .font(.system(size: 27, weight: .semibold, design: .rounded)).tracking(-0.5)
            }
            Text("If AI Chat Exporter helps you, you can support its development via crypto.")
                .font(.system(size: 13)).foregroundStyle(Palette.muted).padding(.top, 6)

            VStack(alignment: .leading, spacing: 20) {
                VStack(alignment: .leading, spacing: 9) {
                    fieldLabel("NETWORK", detail: "Select a network to view QR code")
                    HStack(spacing: 8) {
                        ForEach(DonationNetwork.allCases) { network in
                            let selected = model.selectedNetwork == network
                            Button {
                                model.selectedNetwork = network
                                model.copiedAddress = false
                            } label: {
                                HStack(spacing: 6) {
                                    Circle()
                                        .fill(network.accentColor)
                                        .frame(width: 7, height: 7)
                                    Text(network.rawValue)
                                        .font(.system(size: 12, weight: .semibold))
                                        .foregroundStyle(selected ? .white : Palette.muted)
                                        .lineLimit(1)
                                }
                                .padding(.horizontal, 12).padding(.vertical, 10)
                                .frame(maxWidth: .infinity)
                                .background(selected ? network.accentColor.opacity(0.16) : Palette.raised.opacity(0.55), in: RoundedRectangle(cornerRadius: 10))
                                .overlay(RoundedRectangle(cornerRadius: 10).stroke(selected ? network.accentColor.opacity(0.65) : Palette.line, lineWidth: 1))
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }

                VStack(spacing: 16) {
                    if let url = Bundle.main.url(forResource: model.selectedNetwork.qrResourceName, withExtension: "png"),
                       let qrImage = NSImage(contentsOf: url) {
                        Image(nsImage: qrImage)
                            .resizable()
                            .interpolation(.high)
                            .scaledToFit()
                            .frame(width: 200, height: 200)
                            .padding(12)
                            .background(Color.white, in: RoundedRectangle(cornerRadius: 16))
                            .shadow(color: Color.black.opacity(0.25), radius: 12, y: 6)
                    }

                    VStack(spacing: 8) {
                        Text("\(model.selectedNetwork.rawValue) Wallet Address")
                            .font(.system(size: 11, weight: .semibold))
                            .foregroundStyle(Palette.muted)

                        HStack(spacing: 10) {
                            Text(model.selectedNetwork.address)
                                .font(.system(size: 12, design: .monospaced))
                                .foregroundStyle(.white)
                                .textSelection(.enabled)
                                .lineLimit(1)
                                .truncationMode(.middle)

                            Spacer(minLength: 8)

                            Button {
                                NSPasteboard.general.clearContents()
                                NSPasteboard.general.setString(model.selectedNetwork.address, forType: .string)
                                model.copiedAddress = true
                                DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                                    model.copiedAddress = false
                                }
                            } label: {
                                HStack(spacing: 5) {
                                    Image(systemName: model.copiedAddress ? "checkmark" : "doc.on.doc")
                                        .font(.system(size: 11, weight: .semibold))
                                    Text(model.copiedAddress ? "Copied!" : "Copy")
                                        .font(.system(size: 12, weight: .semibold))
                                }
                                .foregroundStyle(.white)
                                .padding(.horizontal, 12).padding(.vertical, 6)
                                .background(model.copiedAddress ? Color.green.opacity(0.75) : Palette.accent, in: RoundedRectangle(cornerRadius: 7))
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(.horizontal, 12).padding(.vertical, 9)
                        .background(Palette.raised, in: RoundedRectangle(cornerRadius: 9))
                        .overlay(RoundedRectangle(cornerRadius: 9).stroke(Palette.line, lineWidth: 1))
                    }
                }
                .frame(maxWidth: .infinity)
            }
            .padding(20)
            .background(Palette.surface, in: RoundedRectangle(cornerRadius: 14))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(Palette.line, lineWidth: 1))
            .padding(.top, 26)

            HStack(spacing: 8) {
                Image(systemName: "exclamationmark.shield.fill")
                    .foregroundStyle(model.selectedNetwork.accentColor)
                Text("Please send only via the \(model.selectedNetwork.rawValue) network.")
                    .foregroundStyle(Palette.muted)
            }
            .font(.system(size: 12)).padding(.top, 16)

            Spacer(minLength: 20)
        }
        .padding(.horizontal, 34)
        .padding(.top, 34)
        .frame(maxWidth: 760, alignment: .leading)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private var servicePicker: some View {
        VStack(alignment: .leading, spacing: 9) {
            fieldLabel("SERVICE", detail: "Choose the source")
            HStack(spacing: 10) {
                ForEach(ExportService.allCases) { service in
                    let selected = model.service == service
                    Button { model.service = service } label: {
                        HStack(spacing: 10) {
                            serviceLogo(for: service, selected: selected)
                                .frame(width: 32, height: 32).background(Palette.raised, in: RoundedRectangle(cornerRadius: 8))
                            VStack(alignment: .leading, spacing: 3) {
                                Text(service.rawValue).font(.system(size: 12, weight: .semibold)).foregroundStyle(.white)
                                Text(service.subtitle).font(.system(size: 10)).foregroundStyle(Palette.muted).lineLimit(1)
                            }
                            Spacer(minLength: 0)
                            if selected { Image(systemName: "checkmark.circle.fill").font(.system(size: 14)).foregroundStyle(Palette.accent) }
                        }
                        .padding(10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(selected ? Palette.accent.opacity(0.1) : Palette.raised.opacity(0.5), in: RoundedRectangle(cornerRadius: 10))
                        .overlay(RoundedRectangle(cornerRadius: 10).stroke(selected ? Palette.accent.opacity(0.55) : Palette.line, lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .disabled(model.isExporting)
                }
            }
        }
    }

    @ViewBuilder
    private func serviceLogo(for service: ExportService, selected: Bool) -> some View {
        if let url = Bundle.main.url(forResource: service.logoName, withExtension: "png"),
           let nsImage = NSImage(contentsOf: url) {
            Image(nsImage: nsImage)
                .resizable()
                .interpolation(.high)
                .scaledToFit()
                .frame(width: 18, height: 18)
                .opacity(selected ? 1.0 : 0.85)
        } else {
            Image(systemName: service.symbol)
                .font(.system(size: 15, weight: .medium))
                .foregroundStyle(selected ? Palette.accent : Palette.muted)
        }
    }

    private func fieldLabel(_ title: String, detail: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.system(size: 10, weight: .bold)).tracking(0.9).foregroundStyle(Palette.muted)
            Spacer()
            Text(detail).font(.system(size: 10)).foregroundStyle(Palette.muted.opacity(0.78))
        }
    }

    private func downloadProgress(_ progress: InstallProgress) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 9) {
                Image(systemName: "arrow.down.circle.fill").foregroundStyle(Palette.cyan)
                Text(progress.label ?? "Preparing export…")
                    .font(.system(size: 12, weight: .semibold)).foregroundStyle(.white)
                Spacer()
            }
        }
        .padding(13)
        .background(Palette.raised.opacity(0.65), in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).stroke(Palette.line, lineWidth: 1))
    }
}
