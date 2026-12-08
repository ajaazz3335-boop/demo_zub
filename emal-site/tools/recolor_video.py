#!/usr/bin/env python3
"""Перекраска видео и постеров в палитру Luxury Ivory (карта градиента по яркости).

Исходные «голубые» файлы лежат в public/video/_blue-originals/ и не меняются.
Результат записывается в public/video/ под прежними именами, build.py ничего не замечает.

    python tools/recolor_video.py            # всё
    python tools/recolor_video.py hero       # только hero (зуб + постер)
    python tools/recolor_video.py footer     # только подвал (лента + постер)

Требуется ffmpeg (libx264, libwebp) и Pillow.
Карта: яркость кадра -> цвет. Тень -> Midnight Navy, свет -> Champagne -> Warm Ivory.
"""
import os, subprocess, sys

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(R, 'public/video/_blue-originals')
DST = os.path.join(R, 'public/video')

# (яркость 0..1, (R, G, B))
# hero: стеклянный зуб на белом фоне. Белый фон ролика = Warm Ivory (#F5F1E9), ровно цвет страницы:
# так диск вокруг зуба незаметен без mix-blend-mode (multiply в браузерах работает ненадёжно).
HERO = [(0, (14, 22, 34)), (.22, (30, 40, 56)), (.42, (104, 96, 86)), (.62, (178, 156, 116)),
        (.80, (218, 206, 184)), (.93, (238, 232, 220)), (.985, (246, 242, 234)), (1, (246, 242, 234))]
# footer: лента света в тёмной карточке. Тень = Midnight Navy (#111C2B), свет = Champagne (#B99A68).
FOOTER = [(0, (13, 20, 31)), (.06, (17, 28, 43)), (.2, (27, 38, 55)), (.4, (70, 70, 72)),
          (.55, (130, 112, 86)), (.72, (185, 154, 104)), (.88, (228, 212, 182)), (1, (248, 243, 233))]


def curves(stops):
    ch = []
    for c, name in enumerate('rgb'):
        pts = ' '.join(f'{x:.4f}/{col[c] / 255:.4f}' for x, col in stops)
        ch.append(f"{name}='{pts}'")
    return 'curves=' + ':'.join(ch) + ':interp=pchip'


GRAY = 'colorchannelmixer=.299:.587:.114:0:.299:.587:.114:0:.299:.587:.114:0'


def run(cmd):
    subprocess.run(cmd, check=True)


def encode(src, dst, stops, extra_vf='', crf=24, profile='high', tags=(), g=None):
    vf = ','.join(x for x in ['format=rgb24', GRAY, curves(stops), extra_vf, 'format=yuv420p'] if x)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', src, '-an', '-vf', vf, '-c:v', 'libx264', '-preset', 'slow',
           '-crf', str(crf), '-profile:v', profile, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', *tags]
    if g:
        cmd += ['-g', str(g), '-keyint_min', str(g), '-sc_threshold', '0']
    run(cmd + [dst])


def poster(video, dst, t, size):
    tmp = dst + '.png'
    run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-i', video, '-frames:v', '1', '-vf', f'scale={size}', tmp])
    from PIL import Image
    Image.open(tmp).convert('RGB').save(dst, 'WEBP', quality=82, method=6)
    os.remove(tmp)


def hero():
    out = os.path.join(DST, 'hero-tooth.mp4')
    encode(os.path.join(SRC, 'hero-tooth.mp4'), out, HERO, crf=24, profile='high',
           tags=('-colorspace', 'smpte170m', '-color_primaries', 'bt709', '-color_trc', 'iec61966-2-1'))
    poster(out, os.path.join(DST, 'hero-poster.webp'), 0, '720:720')


def footer():
    out = os.path.join(DST, 'footer-ambient.mp4')
    encode(os.path.join(SRC, 'footer-ambient.mp4'), out, FOOTER, crf=24, profile='main', g=30)
    poster(out, os.path.join(DST, 'footer-poster.webp'), 5, '540:648')


if __name__ == '__main__':
    what = sys.argv[1:] or ['hero', 'footer']
    for w in what:
        {'hero': hero, 'footer': footer}[w]()
        print('ok', w)
    for f in ('hero-tooth.mp4', 'hero-poster.webp', 'footer-ambient.mp4', 'footer-poster.webp'):
        print(f, os.path.getsize(os.path.join(DST, f)) // 1024, 'KB')
