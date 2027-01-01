import Foundation

/// Puts a downloaded version in the place of the running app.
///
/// First the new app is copied next to the old one and checked. Only then, when the app is about to close, the two
/// change places. If anything goes wrong on the way, the old app stays or comes back.
public struct UpdateInstaller: Sendable {
    /// The app that is running, such as /Applications/Kashida.app.
    public let bundle: URL
    public var identifier = "com.kashida.app"
    /// Where the system's own tools are. Tests put stand-ins here.
    public var hdiutil = "/usr/bin/hdiutil", ditto = "/usr/bin/ditto", codesign = "/usr/bin/codesign", open = "/usr/bin/open"

    public init(bundle: URL) { self.bundle = bundle.standardizedFileURL }

    public enum Problem: Error, Equatable {
        /// Runs from a disk image, or from where macOS put it because it was never moved out of Downloads.
        case notInApplications
        /// The folder the app is in cannot be changed by this person.
        case noPermission
        case damaged
        case failed(String)
    }

    private var folder: URL { bundle.deletingLastPathComponent() }
    /// Hidden, and in the same folder, so that changing places is only a change of name.
    public var fresh: URL { folder.appendingPathComponent(".\(bundle.lastPathComponent).update", isDirectory: true) }
    private var old: URL { folder.appendingPathComponent(".\(bundle.lastPathComponent).old", isDirectory: true) }

    /// Nil if the app can replace itself where it is.
    public var obstacle: Problem? {
        let path = bundle.path
        if bundle.pathExtension != "app" || path.contains("/AppTranslocation/") || path.hasPrefix("/Volumes/") { return .notInApplications }
        let fm = FileManager.default
        return fm.isWritableFile(atPath: folder.path) && fm.isWritableFile(atPath: path) ? nil : .noPermission
    }

    /// Copies the app out of the disk image to its place next to the running one, and checks it.
    public func prepare(image: URL, version: String) throws {
        if let obstacle { throw obstacle }
        let fm = FileManager.default
        let mount = image.deletingLastPathComponent().appendingPathComponent("image-\(UUID().uuidString.prefix(8))", isDirectory: true)
        try fm.createDirectory(at: mount, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: mount) }
        try run(hdiutil, ["attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mount.path, image.path])
        var detached = false
        defer { if !detached { try? run(hdiutil, ["detach", mount.path, "-force"]) } }

        let app = mount.appendingPathComponent("Kashida.app", isDirectory: true)
        guard describes(app, version: version) else { throw Problem.damaged }
        try? fm.removeItem(at: fresh)
        do {
            try run(ditto, [app.path, fresh.path])
            guard describes(fresh, version: version) else { throw Problem.damaged }
            do { try run(codesign, ["--verify", fresh.path]) } catch { throw Problem.damaged }
        } catch {
            try? fm.removeItem(at: fresh)
            throw error
        }
        try? run(hdiutil, ["detach", mount.path, "-force"])
        detached = true
    }

    /// Whether `app` is Kashida, in that version, with a program inside.
    private func describes(_ app: URL, version: String) -> Bool {
        let contents = app.appendingPathComponent("Contents", isDirectory: true)
        guard let data = try? Data(contentsOf: contents.appendingPathComponent("Info.plist")),
              let info = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any],
              info["CFBundleIdentifier"] as? String == identifier,
              let has = (info["CFBundleShortVersionString"] as? String).flatMap(AppVersion.init), let wanted = AppVersion(version), has == wanted,
              let program = info["CFBundleExecutable"] as? String, !program.contains("/") else { return false }
        return FileManager.default.isExecutableFile(atPath: contents.appendingPathComponent("MacOS").appendingPathComponent(program).path)
    }

    /// The new app takes the place of the old one.
    public func swap() throws {
        let fm = FileManager.default
        guard fm.fileExists(atPath: fresh.path) else { throw Problem.damaged }
        try? fm.removeItem(at: old)
        do { try fm.moveItem(at: bundle, to: old) } catch { throw Problem.noPermission }
        do { try fm.moveItem(at: fresh, to: bundle) } catch {
            try? fm.moveItem(at: old, to: bundle)
            throw Problem.failed(error.localizedDescription)
        }
        try? fm.removeItem(at: old)
    }

    /// Opens the app again as soon as the process `pid` has ended.
    public func reopen(after pid: Int32) throws {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "n=0; while kill -0 \"$1\" 2>/dev/null && [ $n -lt 300 ]; do sleep 0.1; n=$((n+1)); done; exec \"$2\" \"$3\"", "sh", String(pid), open, bundle.path]
        p.standardInput = FileHandle.nullDevice; p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        try p.run()
    }

    /// Clears what an update that was cut short has left behind.
    public func tidy() {
        let fm = FileManager.default
        try? fm.removeItem(at: fresh)
        if fm.fileExists(atPath: bundle.path) { try? fm.removeItem(at: old) }
    }

    private func run(_ tool: String, _ arguments: [String]) throws {
        // Errors go to a file: a helper that outlives the tool could keep a pipe open for ever.
        let fm = FileManager.default, log = fm.temporaryDirectory.appendingPathComponent("kashida-\(UUID().uuidString).log")
        _ = fm.createFile(atPath: log.path, contents: nil)
        defer { try? fm.removeItem(at: log) }
        let p = Process(), said = try? FileHandle(forWritingTo: log)
        p.executableURL = URL(fileURLWithPath: tool); p.arguments = arguments
        p.standardInput = FileHandle.nullDevice; p.standardOutput = FileHandle.nullDevice; p.standardError = said ?? FileHandle.nullDevice
        do { try p.run() } catch { throw Problem.failed(error.localizedDescription) }
        p.waitUntilExit()
        try? said?.close()
        guard p.terminationStatus == 0 else {
            let text = ((try? String(contentsOf: log, encoding: .utf8)) ?? "").prefix(300).trimmingCharacters(in: .whitespacesAndNewlines)
            throw Problem.failed(text.isEmpty ? "\(URL(fileURLWithPath: tool).lastPathComponent) stopped with \(p.terminationStatus)." : text)
        }
    }
}
