# WordBook

A local macOS vocabulary notebook for TOEFL study. It runs as a desktop app and does not require a browser or a web server.

## Run

- Double-click `单词本.app`
- Or double-click `run.command`
- Or run `python3 src/vocab_app.py` from this directory
- To pin the app to the Dock, double-click `添加到程序坞.command`
- Closing the red window button only hides the window; the app keeps running in the Dock. Click the Dock icon to reopen it, and use `Cmd+Q` to quit for real.

On first launch, the app imports words from `托福乱序.xlsx` and stores your personal notebook in `data/vocab.db`.

## Features

- Search English words or phrases and automatically add them to your notebook.
- Track search count and search history for every saved entry. Any item in the notebook shows at least one search count.
- Inline gray autocomplete while typing; press Tab or Right Arrow to accept a suggestion.
- Add custom words or phrases that are not in the source dictionary.
- Import vocabulary libraries from `.xlsx`, `.csv`, or `.tsv` files. The importer recognizes columns such as `word/phrase`, `phonetic`, and `definition`.
- Refresh real WidgetKit widget data from the app. The first refresh may trigger a macOS privacy prompt; choose Allow if you want the system widget to read the latest snapshot.
- `Cmd+E` clears the search input; on the practice page it clears unfinished answers.
- Practice supports English-to-Chinese and Chinese-to-English modes, with separate scopes for words, phrases, or all entries.
- Each practice round shows up to 40 entries. Press `Cmd+Enter` to check answers, then use the Next Round button or `Option+N` to retry only the missed items.

## macOS Widget

The real desktop widget is implemented with WidgetKit and must be built with Xcode.

1. Double-click `打开小组件工程.command`.
2. Set your Team for both `WordBookWidgetHost` and `WordBookWidgetExtension`.
3. Run `WordBookWidgetHost` from Xcode.
4. Edit desktop widgets and add `单词本`.

Command-line build check:

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcodebuild \
  -project WidgetKit/WordBookWidget.xcodeproj \
  -scheme WordBookWidgetHost \
  -configuration Debug \
  -derivedDataPath build/DerivedData \
  CODE_SIGNING_ALLOWED=NO \
  build
```

## Answer Checking

English-to-Chinese accepts meaningful Chinese fragments from the definition. Chinese-to-English is case-insensitive and ignores punctuation/spacing differences.
