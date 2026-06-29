#!/bin/zsh
cd "$(dirname "$0")"
export DEVELOPER_DIR="/Applications/Xcode.app/Contents/Developer"
open -a Xcode "WidgetKit/WordBookWidget.xcodeproj"
