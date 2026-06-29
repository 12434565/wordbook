# 单词本 WidgetKit

这是一个真实的 macOS WidgetKit companion 工程，包含：

- `WordBookWidgetHost`：宿主 SwiftUI app
- `WordBookWidgetExtension`：系统 WidgetKit 小组件

主 Python 单词本会把小组件数据写到：

- `~/Library/Group Containers/group.local.vocabbook/widget.json`
- `~/Library/Application Support/WordBookWidget/widget.json`

## 使用

1. 双击项目根目录里的 `打开小组件工程.command`
2. 在 `WordBookWidgetHost` 和 `WordBookWidgetExtension` 两个 target 里设置你的 Team
3. 如果 Xcode 提示 App Group 不可用，把 `group.local.vocabbook` 换成你账号下可用的 App Group，并同步修改：
   - `src/vocab_app.py`
   - `WidgetKit/Shared/WidgetSnapshot.swift`
   - 两个 `.entitlements`
4. 运行 `WordBookWidgetHost`
5. 在桌面编辑小组件，添加“单词本”

主应用里点“刷新小组件”会更新 `widget.json`；第一次写入 App Group 共享目录时，macOS 可能询问是否允许访问其他 App 的数据，点 Allow 后小组件才能读到最新快照。系统小组件按 WidgetKit 时间线刷新。

## 编译验证

不签名只检查工程和 Swift 代码：

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project WidgetKit/WordBookWidget.xcodeproj \
  -scheme WordBookWidgetHost \
  -configuration Debug \
  -derivedDataPath build/DerivedData \
  CODE_SIGNING_ALLOWED=NO \
  build
```
