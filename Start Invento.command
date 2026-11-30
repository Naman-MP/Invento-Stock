#!/bin/zsh
set -eu
cd "${0:A:h}"
if [[ ! -x .venv/bin/uvicorn || ! -d node_modules ]]; then
  print 'Install the dependencies using the Run locally section of README.md, then reopen this launcher.'
  exit 1
fi
npm run dev
