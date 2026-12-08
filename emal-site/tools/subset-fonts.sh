#!/usr/bin/env bash
# Пересборка woff2-подмножеств Manrope (латиница + кириллица + ₽ № « » — …) из public/fonts/manrope-*.ttf.
# Нужно: pip install fonttools brotli
set -e
cd "$(dirname "$0")/../public/fonts"
for w in 400 500 800; do
  pyftsubset manrope-$w.ttf \
    --unicodes="U+0020-007E,U+00A0-00FF,U+0131,U+0152-0153,U+02C6,U+02DA,U+02DC,U+0400-045F,U+0490-0491,U+2010-2015,U+2018-201E,U+2020-2022,U+2026,U+2030,U+2039-203A,U+20AC,U+20BD,U+2116,U+2122,U+2190-2193,U+2212" \
    --layout-features='kern,liga,calt,tnum,pnum,locl,case,ccmp,mark,mkmk' \
    --flavor=woff2 --no-hinting --desubroutinize --output-file=manrope-$w.woff2
done
