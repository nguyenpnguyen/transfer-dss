#!/usr/bin/env bash
# Download the Transfermarkt dataset (Kaggle: davidcariboo/player-scores) into data/raw.
# Needs the kaggle CLI with ~/.kaggle/credentials.json (or kaggle.json).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/raw
for f in competitions clubs players player_valuations games appearances transfers; do
  [ -f "data/raw/$f.csv" ] && continue
  kaggle datasets download davidcariboo/player-scores -f "$f.csv" -p data/raw --unzip -q
  # older CLI versions leave a .zip behind instead of unzipping
  if [ -f "data/raw/$f.csv.zip" ]; then unzip -oq "data/raw/$f.csv.zip" -d data/raw && rm "data/raw/$f.csv.zip"; fi
done
ls -lh data/raw
