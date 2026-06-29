import SwiftUI
import WidgetKit

struct WordBookEntry: TimelineEntry {
    let date: Date
    let snapshot: WordBookSnapshot
}

struct WordBookProvider: TimelineProvider {
    func placeholder(in context: Context) -> WordBookEntry {
        WordBookEntry(date: Date(), snapshot: .placeholder)
    }

    func getSnapshot(in context: Context, completion: @escaping (WordBookEntry) -> Void) {
        completion(WordBookEntry(date: Date(), snapshot: WordBookSnapshotStore.load()))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<WordBookEntry>) -> Void) {
        let entry = WordBookEntry(date: Date(), snapshot: WordBookSnapshotStore.load())
        let next = Calendar.current.date(byAdding: .minute, value: 30, to: Date()) ?? Date().addingTimeInterval(1800)
        completion(Timeline(entries: [entry], policy: .after(next)))
    }
}

struct WordBookWidgetView: View {
    let entry: WordBookEntry

    var body: some View {
        ZStack {
            LinearGradient(
                colors: [Color(red: 0.88, green: 0.98, blue: 0.95), Color(red: 0.78, green: 0.93, blue: 0.95)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )

            VStack(alignment: .leading, spacing: 8) {
                Text(entry.snapshot.word)
                    .font(.system(size: 24, weight: .bold, design: .rounded))
                    .foregroundStyle(Color(red: 0.04, green: 0.42, blue: 0.39))
                    .lineLimit(1)
                    .minimumScaleFactor(0.65)

                if !entry.snapshot.phonetic.isEmpty {
                    Text(entry.snapshot.phonetic)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }

                Text(entry.snapshot.definition)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(.primary)
                    .lineLimit(3)
                    .minimumScaleFactor(0.8)

                Spacer(minLength: 0)

                if entry.snapshot.searchCount > 0 {
                    Text("搜索 \(entry.snapshot.searchCount) 次")
                        .font(.caption2.bold())
                        .foregroundStyle(Color(red: 0.05, green: 0.47, blue: 0.56))
                }
            }
            .padding(16)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .containerBackground(.clear, for: .widget)
    }
}

struct WordBookWidget: Widget {
    let kind = "WordBookWidget"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: kind, provider: WordBookProvider()) { entry in
            WordBookWidgetView(entry: entry)
        }
        .configurationDisplayName("单词本")
        .description("在桌面显示一个来自单词本的单词。")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

@main
struct WordBookWidgetBundle: WidgetBundle {
    var body: some Widget {
        WordBookWidget()
    }
}
