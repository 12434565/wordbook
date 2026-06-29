# 单词本

一个本地运行的 macOS 单词本，不需要浏览器或服务器。

## 运行

- 双击 `单词本.app`
- 或双击 `run.command`
- 或在当前目录运行：`python3 src/vocab_app.py`
- 想固定到程序坞，双击 `添加到程序坞.command`
- 点红色关闭按钮只会收起窗口，应用继续在程序坞运行；点程序坞图标会重新打开窗口，`Cmd+Q` 才会真正退出

首次启动会从 `托福乱序.xlsx` 导入词库，并在 `data/vocab.db` 保存你的个人单词本。

## 功能

- 搜索英文单词或词组，按回车或点“添加”后自动加入单词本
- 每次搜索成功都会记录搜索次数；搜索详情里会逐行显示每一次搜索时间，“我的单词”表格里显示次数和最近搜索。只要已经在单词本里，次数至少显示为 1
- 输入时显示浅灰色联想补全，按 Tab 或右方向键接受补全
- 点“新词/词组”可以手动添加原词库里没有的单词或词组，保存后会同时进入词库和单词本
- 点“导入词库”可以导入 `.xlsx`、`.csv`、`.tsv`，会自动识别“单词/词组 / 音标 / 解释”或 `word/phrase / phonetic / definition` 这类列名
- 点“刷新小组件”会导出真实 WidgetKit 小组件读取的数据；这一步第一次可能触发 macOS 权限提示，点 Allow 即可
- `Cmd+E` 清空搜索页输入；背诵页会清空还没答对的输入
- 背诵支持“英译中”和“中译英”，并可选择单词、词组或全部，每组最多 40 个
- `Cmd+Enter` 判断；判断后会先显示错题正确答案，再点“下一轮”继续，`Option+N` 也可进入下一轮

## 真实 macOS 小组件

真实桌面小组件需要 Xcode 构建 WidgetKit extension：

1. 双击 `打开小组件工程.command`
2. 给 `WordBookWidgetHost` 和 `WordBookWidgetExtension` 设置你的 Team
3. 运行 `WordBookWidgetHost`
4. 桌面右键编辑小组件，添加“单词本”

命令行编译验证：

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project WidgetKit/WordBookWidget.xcodeproj \
  -scheme WordBookWidgetHost \
  -configuration Debug \
  -derivedDataPath build/DerivedData \
  CODE_SIGNING_ALLOWED=NO \
  build
```

英译中会接受你输入的中文含义片段；中译英按英文单词大小写不敏感判断。
