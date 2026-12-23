#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
output=$(.venv/bin/python -IB -m quantlab.laptop_compare "$@")
print -r -- "$output"
report=$(print -r -- "$output" | /usr/bin/tail -2 | /usr/bin/head -1)
[[ -f "$report" && "$report" == "$HOME"/.quantlab/history/exploration-p17/laptop-comparisons/*.html ]]
/usr/bin/open "$report"
