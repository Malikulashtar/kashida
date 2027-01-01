// Kashida for the Mac: a window around Kashida.html, with native menus, Open and Save panels and updates.
// Your artwork is not sent anywhere; the page and its engine come from inside the app.
import AppKit
import UniformTypeIdentifiers
import WebKit

@MainActor
final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate, NSMenuItemValidation, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    var window: NSWindow!, web: WKWebView!
    let files = Files(), recent = NSMenu(title: "Open Recent")
    var ready = false, dirty = false, asking = false, can: Set<String> = []
    var waiting: [URL] = []
    let testFolder = ProcessInfo.processInfo.environment["KASHIDA_TEST"].map { URL(fileURLWithPath: $0, isDirectory: true) }

    func applicationDidFinishLaunching(_ note: Notification) {
        let c = WKWebViewConfiguration()
        files.testFolder = testFolder
        c.setURLSchemeHandler(files, forURLScheme: "kashida")
        c.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "kashida")
        c.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1440, height: 900), configuration: c)
        web.navigationDelegate = self; web.uiDelegate = self
        web.underPageBackgroundColor = NSColor(red: 0.075, green: 0.078, blue: 0.09, alpha: 1)
        window = NSWindow(contentRect: web.frame, styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Kashida"; window.contentView = web; window.delegate = self
        window.appearance = NSAppearance(named: .darkAqua); window.minSize = NSSize(width: 720, height: 560)
        window.center(); window.setFrameAutosaveName("Kashida"); window.isReleasedWhenClosed = false
        NSApp.mainMenu = menu()
        window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        web.load(URLRequest(url: URL(string: "kashida://app/index.html")!))
        if let t = testFolder { SelfTest(self, t).start() } else { Updater.shared.start() }
    }
    func applicationDidBecomeActive(_ note: Notification) { if testFolder == nil, window != nil { Updater.shared.tick() } }

    // MARK: what the page asks for
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage, replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard let b = m.body as? [String: Any], let type = b["type"] as? String else { return replyHandler(false, nil) }
        let done: (Any) -> Void = { replyHandler($0, nil) }
        switch type {
        case "state":
            dirty = b["dirty"] as? Bool ?? false; can = Set(b["can"] as? [String] ?? [])
            window.isDocumentEdited = dirty; window.title = (b["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Kashida"; window.representedURL = files.url(b["at"])
            if !ready { ready = true; let w = waiting; waiting = []; if !w.isEmpty { open(w) } }
            done(true)
        case "choose":
            let p = NSOpenPanel(); p.allowedContentTypes = readable; p.allowsMultipleSelection = b["many"] as? Bool ?? false; p.canChooseDirectories = p.allowsMultipleSelection
            p.beginSheetModal(for: window) { done($0 == .OK ? self.files.describe(p.urls) : []) }
        case "folder": files.folder(in: window, done: done)
        case "begin": files.begin(b, in: window, done: done)
        case "part": done(files.part(b))
        case "end": done(files.end(b, in: window))
        case "show": if let u = files.url(b["at"]) { NSWorkspace.shared.activateFileViewerSelecting([u]) }; done(true)
        case "copy":
            let board = NSPasteboard.general, item = NSPasteboardItem(), read = { (k: String) in (b[k] as? String).flatMap { Data(base64Encoded: $0) } }
            board.clearContents()
            if let d = read("pdf") { item.setData(d, forType: .pdf) }
            if let d = read("svg") { item.setData(d, forType: NSPasteboard.PasteboardType("public.svg-image")) }
            if let d = read("png") { item.setData(d, forType: .png) }
            if let t = b["text"] as? String { item.setString(t, forType: .string) }
            done(board.writeObjects([item]))
        default: done(false)
        }
    }

    // MARK: opening
    func application(_ app: NSApplication, open urls: [URL]) { if ready { open(urls) } else { waiting += urls } }
    func open(_ urls: [URL]) {
        window.makeKeyAndOrderFront(nil)
        for u in urls where u.isFileURL { NSDocumentController.shared.noteNewRecentDocumentURL(u) }
        web.callAsyncJavaScript("window.kashida.take(files)", arguments: ["files": files.describe(urls)], in: nil, in: .page)
    }
    @objc func openPanel(_ s: Any?) {
        let p = NSOpenPanel(); p.allowedContentTypes = readable; p.allowsMultipleSelection = true; p.canChooseDirectories = true
        p.beginSheetModal(for: window) { if $0 == .OK { self.open(p.urls) } }
    }
    func webView(_ w: WKWebView, runOpenPanelWith q: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable ([URL]?) -> Void) {
        let p = NSOpenPanel(); p.allowedContentTypes = readable; p.allowsMultipleSelection = q.allowsMultipleSelection
        p.beginSheetModal(for: window) { completionHandler($0 == .OK ? p.urls : nil) }
    }
    @objc func openRecent(_ i: NSMenuItem) { if let u = i.representedObject as? URL { if FileManager.default.fileExists(atPath: u.path) { open([u]) } else { ask("“\(u.lastPathComponent)” is not there any more.", "", ["OK"]) { _ in } } } }
    func menuNeedsUpdate(_ m: NSMenu) {
        m.removeAllItems()
        for u in NSDocumentController.shared.recentDocumentURLs {
            let i = NSMenuItem(title: u.lastPathComponent, action: #selector(openRecent(_:)), keyEquivalent: ""); i.target = self; i.representedObject = u
            let icon = NSWorkspace.shared.icon(forFile: u.path); icon.size = NSSize(width: 16, height: 16); i.image = icon; m.addItem(i)
        }
        if m.items.isEmpty { let i = NSMenuItem(title: "No Recent Files", action: nil, keyEquivalent: ""); i.isEnabled = false; m.addItem(i) }
        else { m.addItem(.separator()); let i = NSMenuItem(title: "Clear Menu", action: #selector(NSDocumentController.clearRecentDocuments(_:)), keyEquivalent: ""); i.target = NSDocumentController.shared; m.addItem(i) }
    }

    // MARK: questions and links
    func ask(_ text: String, _ info: String = "", _ buttons: [String], _ done: @escaping (Int) -> Void) {
        let a = NSAlert(); a.messageText = text; a.informativeText = info; buttons.forEach { a.addButton(withTitle: $0) }
        a.beginSheetModal(for: window) { done($0.rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue) }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable (Bool) -> Void) { ask(m, "", ["Continue", "Cancel"]) { completionHandler($0 == 0) } }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping @MainActor @Sendable () -> Void) { ask(m, "", ["OK"]) { _ in completionHandler() } }
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, ["http", "https", "mailto"].contains(u.scheme ?? "") { NSWorkspace.shared.open(u); return decisionHandler(.cancel) }
        decisionHandler(a.request.url?.isFileURL == true ? .cancel : .allow)
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
        ready = false; dirty = false; can = []
        ask("Kashida ran out of memory and has to start again.", "Choose a smaller part of the page, fewer files at once, or a lower resolution.", ["OK"]) { _ in w.reload() }
    }

    // MARK: closing
    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard dirty else { return testFolder != nil || Updater.shared.finish() ? .terminateNow : .terminateCancel }
        guard !asking else { return .terminateCancel }
        asking = true; window.makeKeyAndOrderFront(nil)
        ask("Save your work before you quit?", "Changes you have not saved will be lost.", ["Save", "Cancel", "Don’t Save"]) { answer in
            let leave = { self.asking = false; self.dirty = false; DispatchQueue.main.async { NSApp.terminate(nil) } }, stay = { self.asking = false; Updater.shared.stay() }
            if answer == 2 { return leave() }
            guard answer == 0 else { return stay() }
            self.web.callAsyncJavaScript("return await window.kashida.saveAll()", arguments: [:], in: nil, in: .page) { r in
                if case .success(let v) = r, v as? Bool == true { leave() } else { stay() }
            }
        }
        return .terminateCancel
    }
    func windowShouldClose(_ w: NSWindow) -> Bool { NSApp.terminate(nil); return false }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    // MARK: menu
    @objc func command(_ i: NSMenuItem) { web.callAsyncJavaScript("window.kashida.run(what)", arguments: ["what": i.representedObject as? String ?? ""], in: nil, in: .page) }
    @objc func checkForUpdates(_ s: Any?) { Updater.shared.checkNow(s) }
    @objc func toggleUpdates(_ s: Any?) { Updater.shared.isAutomatic.toggle() }
    func validateMenuItem(_ i: NSMenuItem) -> Bool {
        if i.action == #selector(toggleUpdates(_:)) { i.state = Updater.shared.isAutomatic ? .on : .off; return true }
        if i.action == #selector(checkForUpdates(_:)) { return !Updater.shared.isBusy }
        guard i.action == #selector(command(_:)) else { return true }
        return ready && can.contains(i.representedObject as? String ?? "")
    }
    func menu() -> NSMenu {
        let bar = NSMenu()
        @discardableResult func add(_ title: String, _ items: [NSMenuItem]) -> NSMenu { let m = NSMenu(title: title); items.forEach(m.addItem); let i = NSMenuItem(); i.submenu = m; bar.addItem(i); return m }
        func item(_ t: String, _ a: Selector?, _ k: String = "", _ mods: NSEvent.ModifierFlags = .command, mine: Bool = false) -> NSMenuItem { let i = NSMenuItem(title: t, action: a, keyEquivalent: k); i.keyEquivalentModifierMask = mods; if mine { i.target = self }; return i }
        func page(_ t: String, _ c: String, _ k: String = "", _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem { let i = item(t, #selector(command(_:)), k, mods, mine: true); i.representedObject = c; return i }
        let shift: NSEvent.ModifierFlags = [.command, .shift]
        add("Kashida", [item("About Kashida", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), item("Check for Updates…", #selector(checkForUpdates(_:)), mine: true), item("Look for Updates Automatically", #selector(toggleUpdates(_:)), mine: true), .separator(),
            item("Hide Kashida", #selector(NSApplication.hide(_:)), "h"), item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]), item("Show All", #selector(NSApplication.unhideAllApplications(_:))), .separator(), item("Quit Kashida", #selector(NSApplication.terminate(_:)), "q")])
        let again = item("Open Recent", nil); again.submenu = recent; recent.delegate = self
        add("File", [item("Open…", #selector(openPanel(_:)), "o", mine: true), again, .separator(), page("Save", "save", "s"), page("Save As…", "saveas", "s", shift), page("Save This File on Its Own…", "saveone"), .separator(), page("Export…", "export", "e"), .separator(), item("Close", #selector(NSWindow.performClose(_:)), "w")])
        add("Edit", [page("Undo", "undo", "z"), page("Redo", "redo", "z", shift), .separator(), item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"), page("Copy Artwork", "copy", "c", shift), item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        add("Go", [page("Home", "home", "0", shift), page("Single Artwork", "single", "1", shift), page("Batch Processing", "batch", "2", shift), .separator(), page("Next File", "next", "\u{F703}"), page("Previous File", "prev", "\u{F702}")])
        add("View", [page("Zoom In", "in", "+"), page("Zoom Out", "out", "-"), page("Fit in Window", "fit", "0"), .separator(), item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        NSApp.windowsMenu = add("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Zoom", #selector(NSWindow.performZoom(_:)))])
        NSApp.helpMenu = add("Help", [page("Keyboard Shortcuts", "keys", "/")])
        return bar
    }
}

/// Drives the finished app the way a person would: KASHIDA_TEST=<folder> Kashida.app/Contents/MacOS/Kashida
@MainActor
final class SelfTest {
    let app: App, folder: URL, begun = Date()
    init(_ a: App, _ f: URL) { app = a; folder = f }
    func start() {
        let script = (try? String(contentsOf: folder.appendingPathComponent("test.js"), encoding: .utf8)) ?? "throw new Error('no test.js')"
        func go() {
            guard app.ready else { if Date().timeIntervalSince(begun) > 60 { finish("FAIL the page did not start") } else { DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { go() } }; return }
            app.web.callAsyncJavaScript(script, arguments: [:], in: nil, in: .page) { r in
                switch r { case .success(let v): self.finish(v as? String ?? "FAIL no answer"); case .failure(let e): self.finish("FAIL \(e) \((e as NSError).userInfo)") }
            }
        }
        go()
    }
    func finish(_ text: String) {
        app.web.takeSnapshot(with: nil) { image, _ in
            if let t = image?.tiffRepresentation, let p = NSBitmapImageRep(data: t)?.representation(using: .png, properties: [:]) { try? p.write(to: self.folder.appendingPathComponent("window.png")) }
            try? text.write(to: self.folder.appendingPathComponent("result.txt"), atomically: true, encoding: .utf8)
            print(text); exit(text.contains("FAIL") ? 1 : 0)
        }
    }
}

MainActor.assumeIsolated {
    let app = NSApplication.shared, delegate = App()
    app.delegate = delegate                                                     // kept only weakly by the system
    app.setActivationPolicy(.regular)
    withExtendedLifetime(delegate) { app.run() }
}
