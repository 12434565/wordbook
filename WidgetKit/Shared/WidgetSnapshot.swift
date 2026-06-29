import Foundation

struct WordBookSnapshot: Codable, Equatable {
    var word: String
    var phonetic: String
    var definition: String
    var searchCount: Int
    var lastSearchedAt: String
    var updatedAt: String

    static let placeholder = WordBookSnapshot(
        word: "vocabulary",
        phonetic: "[vəˈkæbjəleri]",
        definition: "n. 词汇；词表",
        searchCount: 0,
        lastSearchedAt: "",
        updatedAt: ""
    )
}

enum WordBookSnapshotStore {
    static let appGroupID = "group.local.vocabbook"
    static let fileName = "widget.json"

    static func snapshotURLs() -> [URL] {
        var urls: [URL] = []
        if let groupURL = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupID) {
            urls.append(groupURL.appendingPathComponent(fileName))
        }
        urls.append(FileManager.default
            .homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/WordBookWidget/\(fileName)"))
        return urls
    }

    static func load() -> WordBookSnapshot {
        for url in snapshotURLs() {
            if let data = try? Data(contentsOf: url),
               let snapshot = try? JSONDecoder().decode(WordBookSnapshot.self, from: data) {
                return snapshot
            }
        }
        return .placeholder
    }
}
