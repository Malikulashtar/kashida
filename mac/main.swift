// Kashida for the Mac: a window around Kashida.html, with native menus, Open and Save panels.
// Nothing is sent anywhere; the page and its engine come from inside the app.
import AppKit
import UniformTypeIdentifiers
import WebKit

let projectType = UTType(exportedAs: "com.kashida.project", conformingTo: .json)

/// Gives the page to the web view from inside the app.
final class Inside: NSObject, WKURLSchemeHandler {
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url, url.path == "/" || url.path == "/index.html",
              let file = Bundle.main.url(forResource: "Kashida", withExtension: "html"), let data = try? Data(contentsOf: file, options: .mappedIfSafe) else {
            task.didFailWithError(URLError(.fileDoesNotExist)); return
        }
        task.didReceive(URLResponse(url: url, mimeType: "text/html", expectedContentLength: data.count, textEncodingName: "utf-8"))
        task.didReceive(data); task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    var window: NSWindow!, web: WKWebView!
    var ready = false, dirty = false, hasWork = false, closing = false
    var waiting: [URL] = []
    let testFolder = ProcessInfo.processInfo.environment["KASHIDA_TEST"].map { URL(fileURLWithPath: $0, isDirectory: true) }

    func applicationDidFinishLaunching(_ note: Notification) {
        let c = WKWebViewConfiguration()
        c.setURLSchemeHandler(Inside(), forURLScheme: "kashida")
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
        if let t = testFolder { SelfTest(self, t).start() }
    }

    // MARK: what the page asks for
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage, replyHandler: @escaping (Any?, String?) -> Void) {
        guard let b = m.body as? [String: Any], let type = b["type"] as? String else { return replyHandler(false, nil) }
        switch type {
        case "state":
            dirty = b["dirty"] as? Bool ?? false; hasWork = b["open"] as? Bool ?? false
            window.isDocumentEdited = dirty
            if !ready { ready = true; let w = waiting; waiting = []; w.forEach(open) }
            replyHandler(true, nil)
        case "copy":
            NSPasteboard.general.clearContents()
            replyHandler(NSPasteboard.general.setString(b["text"] as? String ?? "", forType: .string), nil)
        case "save":
            guard let name = b["name"] as? String, let data = Data(base64Encoded: b["data"] as? String ?? "") else { return replyHandler(false, nil) }
            save(name, data) { ok in replyHandler(ok, nil); if self.closing { self.closing = false; if ok { self.dirty = false; DispatchQueue.main.async { NSApp.terminate(nil) } } } }
        default: replyHandler(false, nil)
        }
    }

    func save(_ name: String, _ data: Data, done: @escaping (Bool) -> Void) {
        let write = { (u: URL) in
            do { try data.write(to: u, options: .atomic); done(true) } catch { NSAlert(error: error).beginSheetModal(for: self.window); done(false) }
        }
        if let t = testFolder { return write(t.appendingPathComponent(name)) }
        let p = NSSavePanel(); p.nameFieldStringValue = name; p.canCreateDirectories = true; p.isExtensionHidden = false
        if let t = name.hasSuffix(".kashida") ? projectType : UTType(filenameExtension: (name as NSString).pathExtension) { p.allowedContentTypes = [t] }
        p.beginSheetModal(for: window) { r in if r == .OK, let u = p.url { write(u) } else { done(false) } }
    }

    // MARK: opening
    func application(_ app: NSApplication, open urls: [URL]) { urls.prefix(1).forEach { ready ? open($0) : waiting.append($0) } }
    func open(_ u: URL) {
        DispatchQueue.global(qos: .userInitiated).async {
            let data = try? Data(contentsOf: u).base64EncodedString()
            DispatchQueue.main.async {
                guard let data else { let a = NSAlert(); a.messageText = "“\(u.lastPathComponent)” could not be read."; a.beginSheetModal(for: self.window); return }
                NSDocumentController.shared.noteNewRecentDocumentURL(u)
                self.web.callAsyncJavaScript("window.kashida.open(name, data)", arguments: ["name": u.lastPathComponent, "data": data], in: nil, in: .page)
            }
        }
    }
    let readable: [UTType] = [.png, .jpeg, .tiff, .pdf, .svg, .heic, .webP, .bmp, .gif, projectType]
    @objc func openPanel(_ s: Any?) {
        let p = NSOpenPanel(); p.allowedContentTypes = readable
        p.beginSheetModal(for: window) { if $0 == .OK, let u = p.url { self.open(u) } }
    }
    func webView(_ w: WKWebView, runOpenPanelWith q: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel(); p.allowedContentTypes = readable
        p.beginSheetModal(for: window) { completionHandler($0 == .OK ? p.urls : nil) }
    }

    // MARK: questions and links
    func ask(_ text: String, _ info: String = "", _ buttons: [String], _ done: @escaping (Int) -> Void) {
        let a = NSAlert(); a.messageText = text; a.informativeText = info; buttons.forEach { a.addButton(withTitle: $0) }
        a.beginSheetModal(for: window) { done($0.rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue) }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) { ask(m, "", ["Continue", "Cancel"]) { completionHandler($0 == 0) } }
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) { ask(m, "", ["OK"]) { _ in completionHandler() } }
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, ["http", "https", "mailto"].contains(u.scheme ?? "") { NSWorkspace.shared.open(u); return decisionHandler(.cancel) }
        decisionHandler(a.request.url?.isFileURL == true ? .cancel : .allow)
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
        ready = false; dirty = false; hasWork = false
        ask("Kashida ran out of memory and has to start again.", "Choose a smaller part of the page, or export at a lower resolution.", ["OK"]) { _ in w.reload() }
    }

    // MARK: closing
    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard dirty else { return .terminateNow }
        window.makeKeyAndOrderFront(nil)
        ask("Save your work before you quit?", "Changes you have not saved will be lost.", ["Save", "Cancel", "Don’t Save"]) {
            if $0 == 0 { self.closing = true; self.run("save") }
            if $0 == 2 { self.dirty = false; NSApp.terminate(nil) }
        }
        return .terminateCancel
    }
    func windowShouldClose(_ w: NSWindow) -> Bool { if dirty { NSApp.terminate(nil); return false }; return true }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    // MARK: menu
    func run(_ what: String) { web.evaluateJavaScript("window.kashida.run('\(what)')") }
    @objc func command(_ i: NSMenuItem) { run(i.representedObject as? String ?? "") }
    func validateMenuItem(_ i: NSMenuItem) -> Bool {
        guard let c = i.representedObject as? String else { return true }
        return ready && (hasWork || c == "undo" || c == "redo")
    }
    func menu() -> NSMenu {
        let bar = NSMenu()
        func add(_ title: String, _ items: [NSMenuItem]) { let m = NSMenu(title: title); items.forEach(m.addItem); let i = NSMenuItem(); i.submenu = m; bar.addItem(i) }
        func item(_ t: String, _ a: Selector?, _ k: String = "", _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem { let i = NSMenuItem(title: t, action: a, keyEquivalent: k); i.keyEquivalentModifierMask = mods; return i }
        func page(_ t: String, _ c: String, _ k: String, _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem { let i = item(t, #selector(command(_:)), k, mods); i.representedObject = c; i.target = self; return i }
        let others = item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option])
        add("Kashida", [item("About Kashida", #selector(NSApplication.orderFrontStandardAboutPanel(_:))), .separator(), item("Hide Kashida", #selector(NSApplication.hide(_:)), "h"), others, item("Show All", #selector(NSApplication.unhideAllApplications(_:))), .separator(), item("Quit Kashida", #selector(NSApplication.terminate(_:)), "q")])
        let o = item("Open…", #selector(openPanel(_:)), "o"); o.target = self
        add("File", [o, .separator(), page("Save Project…", "save", "s"), page("Export…", "export", "e"), .separator(), item("Close", #selector(NSWindow.performClose(_:)), "w")])
        add("Edit", [page("Undo", "undo", "z"), page("Redo", "redo", "z", [.command, .shift]), .separator(), item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"), item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        add("View", [page("Zoom In", "in", "+"), page("Zoom Out", "out", "-"), page("Fit in Window", "fit", "0"), .separator(), item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        add("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Zoom", #selector(NSWindow.performZoom(_:)))])
        NSApp.windowsMenu = bar.items.last?.submenu
        return bar
    }
}

/// Drives the finished app the way a person would: KASHIDA_TEST=<folder> Kashida.app/Contents/MacOS/Kashida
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

let delegate = App()
NSApplication.shared.delegate = delegate
NSApplication.shared.setActivationPolicy(.regular)
NSApplication.shared.run()
