import SwiftUI

struct ContentView: View {
    private var snapshot: WordBookSnapshot {
        WordBookSnapshotStore.load()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("单词本小组件")
                .font(.largeTitle.bold())

            Text("这个应用提供真实的 macOS WidgetKit 小组件。添加到桌面后，小组件会读取单词本导出的最新单词快照。")
                .foregroundStyle(.secondary)

            Divider()

            VStack(alignment: .leading, spacing: 8) {
                Text(snapshot.word)
                    .font(.title.bold())
                    .foregroundStyle(.teal)
                if !snapshot.phonetic.isEmpty {
                    Text(snapshot.phonetic)
                        .foregroundStyle(.secondary)
                }
                Text(snapshot.definition)
                    .font(.body)
            }

            Text("在主单词本里点“刷新小组件”后，系统小组件会在下一次时间线刷新时更新。")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
        .padding(28)
        .frame(minWidth: 460, minHeight: 320)
    }
}
