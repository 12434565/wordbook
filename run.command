#!/bin/zsh
cd "$(dirname "$0")"
export PATH="/opt/anaconda3/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
exec /usr/bin/env python3 src/vocab_app.py "$@"
