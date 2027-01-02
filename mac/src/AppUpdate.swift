import Foundation

/// A version number such as 3.1. Missing parts count as zero, so 3 and 3.0 are the same.
public struct AppVersion: Comparable, CustomStringConvertible, Sendable {
    public let parts: [Int]
    public init?(_ text: String) {
        let p = text.trimmingCharacters(in: .whitespaces).split(separator: ".", omittingEmptySubsequences: false).map { Int($0) }
        guard !p.isEmpty, p.count <= 4, !p.contains(where: { $0 == nil || $0! < 0 }) else { return nil }
        parts = p.map { $0! }
    }
    private func part(_ i: Int) -> Int { i < parts.count ? parts[i] : 0 }
    public static func == (a: AppVersion, b: AppVersion) -> Bool { !(a < b) && !(b < a) }
    public static func < (a: AppVersion, b: AppVersion) -> Bool {
        for i in 0..<max(a.parts.count, b.parts.count) where a.part(i) != b.part(i) { return a.part(i) < b.part(i) }
        return false
    }
    public var description: String { parts.map(String.init).joined(separator: ".") }
}

/// The newest version on GitHub, as described by `update.json` in the newest release. `build.sh` writes that file next to the disk image.
public struct AppUpdate: Codable, Equatable, Sendable {
    public var version: String
    /// Name of the disk image. It always comes from the release of that version.
    public var file: String
    public var size: Int
    public var sha256: String
    /// Oldest macOS it runs on.
    public var system: String
    public var notes: [String]

#if TRYOUT
    public static let home = "http://127.0.0.1:8765/"                       // only in the copy that the tests build
#else
    public static let home = "https://github.com/Malikulashtar/kashida/releases/"
#endif
    public static let feed = URL(string: home + "latest/download/update.json")!

    public enum Problem: Error { case unreadable }

    public static func read(_ data: Data) throws -> AppUpdate {
        guard data.count < 100_000, let u = try? JSONDecoder().decode(AppUpdate.self, from: data),
              AppVersion(u.version) != nil, AppVersion(u.system) != nil, u.download != nil,
              u.size > 0, u.size < 500_000_000,
              u.sha256.count == 64, u.sha256.allSatisfy({ $0.isHexDigit }) else { throw Problem.unreadable }
        return u
    }

    /// Where the disk image is. Nil if the name is anything but a plain Kashida disk image.
    public var download: URL? {
        let plain = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ._-")
        guard file.hasPrefix("Kashida"), file.hasSuffix(".dmg"), file.count < 80, !file.contains(".."),
              file.unicodeScalars.allSatisfy(plain.contains),
              let name = file.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) else { return nil }
        return URL(string: AppUpdate.home + "download/v\(version)/" + name)
    }

    /// Whether to offer it to someone who has `installed` on a Mac with `system`.
    public func isUseful(installed: String, system now: String) -> Bool {
        guard let new = AppVersion(version), let old = AppVersion(installed), let needs = AppVersion(system), let has = AppVersion(now) else { return false }
        return new > old && has >= needs
    }
}
