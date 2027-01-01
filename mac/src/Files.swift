// Files between the page and the Mac: the page asks by number and only ever reaches what the person chose.
import AppKit
import UniformTypeIdentifiers
import WebKit

let projectType = UTType(exportedAs: "com.kashida.project", conformingTo: .data)
let readable: [UTType] = [.png, .jpeg, .tiff, .pdf, .svg, .heic, .webP, .bmp, .gif, projectType]

@MainActor
final class Files: NSObject, WKURLSchemeHandler {
    private var known: [Int: URL] = [:], next = 1
    private struct Writer { let temp: URL, to: URL, handle: FileHandle }
    private var writers: [Int: Writer] = [:]
    var testFolder: URL?

    func number(_ u: URL) -> Int { if let n = known.first(where: { $0.value == u })?.key { return n }; next += 1; known[next] = u; return next }
    func url(_ n: Any?) -> URL? { (n as? Int).flatMap { known[$0] } }

    // MARK: reading
    /// The page itself, and the files it was given.
    func webView(_ web: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return }
        let part = url.pathComponents, page = url.path == "/" || url.path == "/index.html"
        let file = page ? Bundle.main.url(forResource: "Kashida", withExtension: "html") : part.count > 2 && part[1] == "file" ? Int(part[2]).flatMap { known[$0] } : nil
        guard let file, let data = try? Data(contentsOf: file, options: .mappedIfSafe),
              let head = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": page ? "text/html; charset=utf-8" : "application/octet-stream", "Content-Length": String(data.count)]) else {
            task.didFailWithError(URLError(.fileDoesNotExist)); return
        }
        task.didReceive(head); task.didReceive(data); task.didFinish()
    }
    func webView(_ web: WKWebView, stop task: WKURLSchemeTask) {}

    /// What the page needs to know to fetch these files. Folders are opened, and their pictures come in the order Finder shows.
    func describe(_ urls: [URL]) -> [[String: Any]] {
        var out: [URL] = []
        for u in urls {
            guard (try? u.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true else { out.append(u); continue }
            let all = FileManager.default.enumerator(at: u, includingPropertiesForKeys: [.contentTypeKey], options: [.skipsHiddenFiles, .skipsPackageDescendants])?.compactMap { $0 as? URL } ?? []
            out += all.filter { f in guard let t = (try? f.resourceValues(forKeys: [.contentTypeKey]))?.contentType else { return false }; return t != projectType && readable.contains { t.conforms(to: $0) } }
                .sorted { $0.path.localizedStandardCompare($1.path) == .orderedAscending }
        }
        return out.map { let n = number($0); return ["name": $0.lastPathComponent, "url": "kashida://app/file/\(n)", "at": n] }
    }

    // MARK: writing, in parts, so that a large file never has to fit in one message
    /// Where to write: the file the work came from, a free name in a folder the person chose, or a question.
    func begin(_ b: [String: Any], in window: NSWindow, done: @escaping (Any) -> Void) {
        guard let name = (b["name"] as? String).map({ $0.replacingOccurrences(of: "/", with: "-").replacingOccurrences(of: ":", with: "-") }), !name.isEmpty, !name.hasPrefix(".") else { return done(false) }
        let start = { (to: URL) in
            let temp = FileManager.default.temporaryDirectory.appendingPathComponent("kashida-\(UUID().uuidString)")
            guard FileManager.default.createFile(atPath: temp.path, contents: nil), let h = try? FileHandle(forWritingTo: temp) else { return done(false) }
            self.next += 1; self.writers[self.next] = Writer(temp: temp, to: to, handle: h)
            done(["writer": self.next, "at": self.number(to), "name": to.lastPathComponent] as [String: Any])
        }
        if let u = url(b["at"]) { return start(u) }
        if let d = url(b["folder"]) { return start(free(name, in: d)) }
        if let t = testFolder { return start(t.appendingPathComponent(name)) }
        let p = NSSavePanel(); p.nameFieldStringValue = name; p.canCreateDirectories = true; p.isExtensionHidden = false
        if let t = name.hasSuffix(".kashida") ? projectType : UTType(filenameExtension: (name as NSString).pathExtension) { p.allowedContentTypes = [t] }
        p.beginSheetModal(for: window) { r in if r == .OK, let u = p.url { start(u) } else { done(false) } }
    }
    func part(_ b: [String: Any]) -> Bool {
        guard let w = (b["writer"] as? Int).flatMap({ writers[$0] }), let d = Data(base64Encoded: b["data"] as? String ?? "") else { return false }
        return (try? w.handle.write(contentsOf: d)) != nil
    }
    /// The finished file takes its place only now, so a file that was there stays whole if anything goes wrong.
    func end(_ b: [String: Any], in window: NSWindow) -> Bool {
        guard let n = b["writer"] as? Int, let w = writers.removeValue(forKey: n) else { return false }
        try? w.handle.close()
        defer { try? FileManager.default.removeItem(at: w.temp) }
        guard b["good"] as? Bool == true else { return false }
        do {
            if FileManager.default.fileExists(atPath: w.to.path) { _ = try FileManager.default.replaceItemAt(w.to, withItemAt: w.temp) } else { try FileManager.default.moveItem(at: w.temp, to: w.to) }
            if w.to.pathExtension == "kashida" { NSDocumentController.shared.noteNewRecentDocumentURL(w.to) }
            return true
        } catch { NSAlert(error: error).beginSheetModal(for: window); return false }
    }
    /// The first name that is not taken, so an existing file is never replaced.
    private func free(_ name: String, in folder: URL) -> URL {
        let base = (name as NSString).deletingPathExtension, ext = (name as NSString).pathExtension
        var u = folder.appendingPathComponent(name), k = 2
        while FileManager.default.fileExists(atPath: u.path) || writers.values.contains(where: { $0.to == u }) { u = folder.appendingPathComponent("\(base) (\(k)).\(ext)"); k += 1 }
        return u
    }
    func folder(in window: NSWindow, done: @escaping (Any) -> Void) {
        if let t = testFolder { return done(["folder": number(t), "name": t.lastPathComponent] as [String: Any]) }
        let p = NSOpenPanel(); p.canChooseDirectories = true; p.canChooseFiles = false; p.canCreateDirectories = true; p.prompt = "Export Here"; p.message = "Choose the folder for the finished files. Nothing already in it is replaced."
        p.beginSheetModal(for: window) { r in if r == .OK, let u = p.url { done(["folder": self.number(u), "name": u.lastPathComponent] as [String: Any]) } else { done(false) } }
    }
}
