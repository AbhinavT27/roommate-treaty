#!/usr/bin/env bash
# Build download/roommate-treaty.zip for the Claude app upload.
# The folder inside must be named exactly "roommate-treaty" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/roommate-treaty.zip && mkdir -p dist/stage/roommate-treaty download
cp -r SKILL.md LICENSE README.md references scripts samples dist/stage/roommate-treaty/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/roommate-treaty.zip roommate-treaty)
rm -rf dist
echo "built download/roommate-treaty.zip"
