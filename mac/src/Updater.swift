import AppKit
import CryptoKit

/// Looks on GitHub for a newer Kashida, asks, and puts it in place of this one. It only reads from GitHub; nothing
/// about the artwork is sent.
@MainActor
final class Updater: NSObject {
    static let shared = Updater()

    private(set) var isBusy = false
    /// Version that is waiting next to this one. It takes its place when the app closes.
    private var ready: String?
    /// Open again after closing.
    private var restarts = false
    private let installer = UpdateInstaller(bundle: Bundle.main.bundleURL)
    private var timer: Timer?
    private var lastCheck = Date.distantPast
    /// Set by "Later": the same version is not offered again until then, or until the app is next opened.
    private var later: (version: String, until: Date)?
    /// A version that was found while the app was in the background or busy with something else.
    private var waiting: AppUpdate?
    private var task: URLSessionDownloadTask?
    private var watch: NSKeyValueObservation?

    private let hour: TimeInterval = 3600
    private static let key = "looksForUpdates"

    var installed: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0" }
    private var system: String { let v = ProcessInfo.processInfo.operatingSystemVersion; return "\(v.majorVersion).\(v.minorVersion).\(v.patchVersion)" }

    var isAutomatic: Bool {
        get { UserDefaults.standard.object(forKey: Updater.key) as? Bool ?? true }
        set { UserDefaults.standard.set(newValue, forKey: Updater.key); if newValue { checkQuietly() } }
    }

    // MARK: Checking

    func start() {
        try? FileManager.default.removeItem(at: folder)
        installer.tidy()
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.tick() }
        timer = Timer.scheduledTimer(withTimeInterval: 300, repeats: true) { _ in Task { @MainActor in Updater.shared.tick() } }
    }

    /// Called every few minutes and whenever the app comes to the front.
    func tick() {
        if let u = waiting { offer(u) } else if Date().timeIntervalSince(lastCheck) > hour { checkQuietly() }
    }

    private func checkQuietly() { if isAutomatic, !isBusy { check(asked: false) } }

    @objc func checkNow(_ sender: Any?) { if !isBusy { check(asked: true) } }

    private func check(asked: Bool) {
        isBusy = true; lastCheck = Date()
        var request = URLRequest(url: AppUpdate.feed, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 20)
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        URLSession.shared.dataTask(with: request) { data, response, _ in
            let good = (response as? HTTPURLResponse)?.statusCode == 200
            let found = good ? data.flatMap { try? AppUpdate.read($0) } : nil
            DispatchQueue.main.async { self.finished(found, asked: asked) }
        }.resume()
    }

    private func finished(_ found: AppUpdate?, asked: Bool) {
        isBusy = false
        guard let u = found else {
            lastCheck = Date().addingTimeInterval(600 - hour)                   // no connection yet, perhaps: again in ten minutes
            if asked { tell("Kashida could not look for updates.", "Check your internet connection and try again.") }
            return
        }
        if asked, let ready, let has = AppVersion(ready), let new = AppVersion(u.version), new <= has { askToRestart(ready); return }
        if u.isUseful(installed: ready ?? installed, system: system) {
            if asked { later = nil }
            offer(u)
        } else if asked {
            if let new = AppVersion(u.version), let old = AppVersion(installed), new > old {
                tell("Kashida \(u.version) needs macOS \(u.system) or later.", "You have Kashida \(installed), the newest version for this Mac.")
            } else {
                tell("You have the newest version.", "Kashida \(installed) is up to date.")
            }
        }
    }

    // MARK: Asking

    /// The window to ask in. Nil while the app is in the background or another question is open.
    private var window: NSWindow? {
        guard NSApp.isActive, NSApp.modalWindow == nil else { return nil }
        let w = NSApp.keyWindow ?? NSApp.mainWindow ?? NSApp.windows.first { $0.isVisible && $0 === (NSApp.delegate as? App)?.window }
        guard let w, w === (NSApp.delegate as? App)?.window, w.attachedSheet == nil else { return nil }
        return w
    }

    private func offer(_ u: AppUpdate) {
        if let l = later, l.version == u.version, l.until > Date() { waiting = nil; return }
        guard !isBusy, let window else { waiting = u; return }
        waiting = nil; isBusy = true
        let a = NSAlert()
        a.messageText = "Kashida \(u.version) is here. Update now?"
        a.informativeText = "You have version \(installed)." + (u.notes.isEmpty ? "" : "\n\nNew in this version:\n" + u.notes.prefix(6).map { "• " + $0 }.joined(separator: "\n"))
        a.addButton(withTitle: "Update"); a.addButton(withTitle: "Later")
        a.beginSheetModal(for: window) { r in
            self.isBusy = false
            if r == .alertFirstButtonReturn { DispatchQueue.main.async { self.download(u, in: window) } } else { self.postpone(u) }
        }
    }

    private func postpone(_ u: AppUpdate) { later = (u.version, Date().addingTimeInterval(24 * hour)) }

    private func tell(_ title: String, _ text: String) {
        let a = NSAlert()
        a.messageText = title; a.informativeText = text
        a.addButton(withTitle: "OK")
        if let window { a.beginSheetModal(for: window) } else { a.runModal() }
    }

    // MARK: Downloading and installing

    private var folder: URL { FileManager.default.temporaryDirectory.appendingPathComponent("Kashida Update", isDirectory: true) }

    private func download(_ u: AppUpdate, in window: NSWindow) {
        guard !isBusy, let from = u.download else { return }
        switch installer.obstacle {
        case .notInApplications?:
            postpone(u)
            tell("Move Kashida to Applications first.", "It is running from the disk image or from Downloads, where it cannot update itself. Drag it onto Applications and open it from there. It will ask you again.")
            return
        case .some:
            postpone(u)
            tell("Kashida cannot update itself here.", "You are not allowed to change the folder it is in. Drag Kashida into the Applications folder of your own account and open it from there.")
            return
        case nil: break
        }
        isBusy = true
        let sheet = DownloadSheet(version: u.version) { self.task?.cancel() }
        window.beginSheet(sheet)

        let folder = self.folder, image = folder.appendingPathComponent(u.file), installer = self.installer
        let task = URLSession.shared.downloadTask(with: URLRequest(url: from, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 60)) { file, response, error in
            // The downloaded file is gone once this closure returns, so it is checked and moved here.
            var good = false
            if let file, (response as? HTTPURLResponse)?.statusCode == 200, let data = try? Data(contentsOf: file, options: .mappedIfSafe), data.count == u.size {
                let sum = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
                if sum == u.sha256.lowercased() {
                    let fm = FileManager.default
                    try? fm.removeItem(at: folder)
                    try? fm.createDirectory(at: folder, withIntermediateDirectories: true)
                    good = (try? fm.moveItem(at: file, to: image)) != nil
                }
            }
            let stopped = (error as? URLError)?.code == .cancelled
            guard good else {
                DispatchQueue.main.async {
                    self.end(sheet, in: window)
                    self.postpone(u)
                    if !stopped { self.tell("The new version could not be downloaded.", "Your Kashida was not changed. Check your internet connection, then choose Check for Updates in the Kashida menu.") }
                }
                return
            }
            DispatchQueue.main.async { self.task = nil; sheet.installing() }
            let result = Result { try installer.prepare(image: image, version: u.version) }
            DispatchQueue.main.async {
                self.end(sheet, in: window)
                switch result {
                case .success:
                    try? FileManager.default.removeItem(at: folder)
                    self.ready = u.version
                    self.askToRestart(u.version)
                case .failure(let e): self.failed(u, e, image: image, in: window)
                }
            }
        }
        watch = task.progress.observe(\.fractionCompleted) { p, _ in
            let f = p.fractionCompleted
            DispatchQueue.main.async { sheet.bar.doubleValue = min(1, max(0, f)) }
        }
        self.task = task
        task.resume()
    }

    private func end(_ sheet: NSWindow, in window: NSWindow) {
        watch = nil; task = nil; isBusy = false
        window.endSheet(sheet)
    }

    private func reason(_ e: Error) -> String {
        switch e as? UpdateInstaller.Problem {
        case .damaged?: return "The downloaded app is not complete."
        case .noPermission?: return "macOS did not allow Kashida to be replaced."
        case .notInApplications?: return "Kashida has to be in Applications."
        case .failed(let text)?: return text
        case nil: return e.localizedDescription
        }
    }

    private func failed(_ u: AppUpdate, _ e: Error, image: URL, in window: NSWindow) {
        postpone(u)
        let a = NSAlert()
        a.messageText = "The update could not be installed."
        a.informativeText = "Your Kashida was not changed. \(reason(e))\n\nYou can try again, or open the disk image and drag the new version onto Applications yourself."
        a.addButton(withTitle: "Try Again"); a.addButton(withTitle: "Cancel"); a.addButton(withTitle: "Open Disk Image")
        a.beginSheetModal(for: window) { r in
            if r == .alertFirstButtonReturn { DispatchQueue.main.async { self.download(u, in: window) } }
            if r == .alertThirdButtonReturn { NSWorkspace.shared.open(image) }
        }
    }

    private func askToRestart(_ version: String) {
        let a = NSAlert()
        a.messageText = "Kashida \(version) is ready."
        a.informativeText = "Restart Kashida to use it. If you choose Later, it will be there the next time you open Kashida."
        a.addButton(withTitle: "Restart Now"); a.addButton(withTitle: "Later")
        let done: (NSApplication.ModalResponse) -> Void = { r in
            guard r == .alertFirstButtonReturn else { return }
            DispatchQueue.main.async {
                self.restarts = true
                NSApp.terminate(nil)                                  // may ask about unsaved work first; see `stay`
            }
        }
        if let window { a.beginSheetModal(for: window, completionHandler: done) } else { done(a.runModal()) }
    }

    /// There was unsaved work and the person went back to it. The update waits until the app closes.
    func stay() { restarts = false }

    /// Called when nothing stands in the way of closing any more. False keeps the app open.
    func finish() -> Bool {
        guard let version = ready else { return true }
        do {
            try installer.swap()
            ready = nil
            if restarts { try? installer.reopen(after: ProcessInfo.processInfo.processIdentifier) }
            return true
        } catch {
            ready = nil
            installer.tidy()
            guard restarts else { return true }
            let a = NSAlert()
            a.messageText = "Kashida \(version) could not be installed."
            a.informativeText = "Your Kashida was not changed. \(reason(error))"
            a.addButton(withTitle: "OK")
            a.runModal()
            return false
        }
    }
}

/// How far the download is.
@MainActor
private final class DownloadSheet: NSWindow {
    let bar = NSProgressIndicator(), label = NSTextField(labelWithString: "")
    private let version: String, stop: () -> Void, button = NSButton(title: "Cancel", target: nil, action: nil)
    init(version: String, stop: @escaping () -> Void) {
        self.version = version; self.stop = stop
        super.init(contentRect: NSRect(x: 0, y: 0, width: 380, height: 124), styleMask: [.titled], backing: .buffered, defer: false)
        appearance = NSAppearance(named: .darkAqua)
        label.stringValue = "Downloading Kashida \(version)"; label.font = .systemFont(ofSize: 13, weight: .semibold)
        bar.isIndeterminate = false; bar.minValue = 0; bar.maxValue = 1
        button.target = self; button.action = #selector(cancel); button.keyEquivalent = "\u{1b}"
        label.frame = NSRect(x: 20, y: 88, width: 340, height: 18); bar.frame = NSRect(x: 20, y: 56, width: 340, height: 20); button.sizeToFit()
        button.setFrameOrigin(NSPoint(x: 364 - button.frame.width, y: 14))
        [label, bar, button].forEach { contentView?.addSubview($0) }
    }
    @objc private func cancel() { stop() }
    func installing() { label.stringValue = "Installing Kashida \(version)"; bar.isIndeterminate = true; bar.startAnimation(nil); button.isEnabled = false }
}
