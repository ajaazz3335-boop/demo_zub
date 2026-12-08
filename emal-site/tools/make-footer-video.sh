#!/bin/bash
# Footer video: абстрактная лента Midnight Navy → Electric Blue.
# FPS=30: источник 24 fps; 20 fps (как было) на экране 60 Гц идёт неровно (кадры через 50/67 мс) и выглядит как «лаг».
#   Смешивание кадров (framerate) даёт ровные 30 вместо дублирования кадров. Ключевой кадр каждую секунду — быстрый старт и ровный стык петли.
# Кроп 900x1080 (под карточку ~350x400), «пинг-понг» (вперёд-назад) вместо стыка: у исходника конец не совпадает с началом.
SRC=${SRC:-hf_20260503_104800_bc43ae09-f494-43e3-97d7-2f8c1692cfd7.mp4}
OUT=${1:-public/video/footer-ambient.mp4}
CRF=${2:-26}              # ниже 28 — иначе блочность у яркой кромки в тёмных градиентах
S=0.5; T=10.5; X=560      # начало, длительность сегмента, сдвиг кропа по X
ffmpeg -v error -y -ss $S -t $T -i $SRC -an -vf "crop=900:1080:$X:0,scale=540:648:flags=lanczos,framerate=fps=30:scene=100,split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0,format=yuv420p" \
 -c:v libx264 -preset slow -crf $CRF -profile:v main -movflags +faststart -g 30 -keyint_min 30 -sc_threshold 0 $OUT
# постер: спокойный кадр (показывается до загрузки и при prefers-reduced-motion)
ffmpeg -v error -y -ss 5 -i $OUT -frames:v 1 -c:v libwebp -q:v 82 ${OUT%/*}/footer-poster.webp
ls -la $OUT ${OUT%/*}/footer-poster.webp
