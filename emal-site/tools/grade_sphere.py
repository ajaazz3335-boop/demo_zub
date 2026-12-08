#!/usr/bin/env python3
"""Hero-видео «стеклянная сфера»: фон → точно цвет страницы, цвет сферы → палитра Luxury Ivory.

Исходник (public/video/_originals/hero-sphere-original.mp4, 2560×1440, голубая сфера на серо-голубом фоне)
НЕ уменьшается: берётся квадрат вокруг сферы в родных пикселях (без масштабирования), 24 к/с как в оригинале.

Как это работает
  1. analyze  Фон статичен (виньетка). Его «пластина» = медиана по времени вне сферы + гладкое заполнение под сферой.
              Заодно находятся центр и радиус сферы и таблицы цвета, общие для всех кадров (без мерцания).
  2. grade    Для каждого кадра: T = кадр / пластина — это «пропускание света» стеклом. Кадр заново «освещается»
              цветом страницы (ivory · T): фон становится ровно #F5F1E9, блики, преломления и прозрачность сохраняются.
              Затем цвет в OKLab: тень → Midnight Navy, середина → Champagne / молочное стекло, свет → белый с холодным оттенком;
              часть исходного голубого хроматизма остаётся (переливы в отражениях). Яркостная структура не трогается.
  3. encode   Шов цикла: короткий кроссфейд хвоста с началом (у вращающейся сферы поза не повторяется, точного стыка в кадрах нет).
              H.264 high, CRF 15, yuv420p, теги цвета как у исходника. Постер = первый кадр ролика.

Запуск целиком (нужны ffmpeg, numpy, opencv-python, scipy, pillow; ~8–10 мин на 1 ядре):
    python tools/grade_sphere.py all
По шагам: analyze → grade 0 80 → grade 80 160 → grade 160 240 → encode.

Регулировка интенсивности (перезапуск grade + encode; analyze повторять не нужно):
    --strength 0..1   насколько применять палитру (0 = исходный голубой цвет сферы на кремовом фоне, 1 = полная палитра)
    --warm   0..2     сила champagne (по умолчанию 1.0)
    --cool   0..2     сила холодных голубых переливов (по умолчанию 1.0)
    --keep   0..2     сколько исходной голубой игры оставить в бликах (по умолчанию 1.0)
Пример: python tools/grade_sphere.py all --strength 0.8 --warm 0.9
"""
import argparse, json, math, os, subprocess, sys
import numpy as np

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DEFAULT = os.path.join(R, 'public/video/_originals/hero-sphere-original.mp4')
OUT_DIR = os.path.join(R, 'public/video')
WORK = os.environ.get('SPHERE_WORK', '/tmp/sphere_work')

IVORY = np.array([245, 241, 233], np.float32) / 255      # = --ivory в src/template.html (#F5F1E9)
# ───────── цветовая математика ─────────
def s2l(x):
    x = np.clip(x, 0, 1); return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)
def l2s(x):
    x = np.clip(x, 0, 1); return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)
M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]], np.float32)
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099], [0.0259040371, 0.7827717662, -0.8086757660]], np.float32)
M1i, M2i = np.linalg.inv(M1).astype(np.float32), np.linalg.inv(M2).astype(np.float32)
lin2lab = lambda x: np.cbrt(np.maximum(x @ M1.T, 0)) @ M2.T
lab2lin = lambda x: ((x @ M2i.T) ** 3) @ M1i.T
IVORY_LIN = s2l(IVORY); BASE = lin2lab(IVORY_LIN).astype(np.float32); LBG = float(BASE[0])
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1))

# Палитра по «глубине» стекла d (0 = тонкое/свет, 1 = самое плотное): (d, оттенок°, хроматичность) в OKLCH.
# Свет — холодный молочный, середина — champagne (оттенок ~80°, без розового и оливкового), глубина — navy.
STOPS = [(0.00, 250, .008), (0.07, 252, .015), (0.22, 82, .015), (0.45, 80, .022), (0.68, 76, .010), (0.80, 255, .022), (1.00, 258, .032)]
PARAMS = dict(strength=1.0, warm=1.0, cool=1.12, keep=1.0, depth=0.85, curve=1.5, milk=0.08)
NB = 32
AXIS = 255   # оттенок холодных переливов в OKLCH (синий; 238° уже уходит в бирюзу и даёт зелёный при смешении с champagne)

def stops_ab(P):
    out = []
    for d, h, c in STOPS:
        k = P['warm'] if h < 150 else P['cool']; r = math.radians(h)
        out.append((d, c * k * math.cos(r), c * k * math.sin(r)))
    return out

def sh(cmd, **kw): return subprocess.run(cmd, check=True, **kw)

def read_frames(src, w, h, vf, start=None, n=None):
    cmd = ['ffmpeg', '-v', 'error']
    if start: cmd += ['-ss', f'{start}']
    cmd += ['-i', src]
    if n: cmd += ['-frames:v', str(n)]
    cmd += ['-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
    return np.frombuffer(p.stdout, np.uint8).reshape(-1, h, w, 3)

# ───────── 1. analyze ─────────
def analyze(a):
    import scipy.ndimage as ndi
    from scipy.interpolate import RBFInterpolator
    os.makedirs(WORK, exist_ok=True)
    info = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,nb_frames,r_frame_rate', '-of', 'json', a.src]))['streams'][0]
    W, H, N = int(info['width']), int(info['height']), int(info['nb_frames']); sc = W // 640
    fr = read_frames(a.src, 640, H * 640 // W, 'scale=640:%d:flags=area' % (H * 640 // W)).astype(np.float32) / 255
    h = fr.shape[1]
    yy, xx = np.mgrid[0:h, 0:640].astype(np.float32)
    sat = (fr.max(3) - fr.min(3)) / (fr.max(3) + 1e-6)
    cs = np.array([[xx[sat[i] > .3].mean(), yy[sat[i] > .3].mean()] for i in range(len(fr))]); c = cs.mean(0)
    Rr = np.hypot(xx - c[0], yy - c[1])
    rs = max(np.percentile(Rr[sat[i] > .3], 99.5) for i in range(len(fr)))
    med = np.median(fr, 0); R0 = rs + 20
    hole = Rr <= R0; sel = (~hole) & (Rr < R0 + 175)
    ms = np.stack([ndi.gaussian_filter(med[..., k], 2.0) for k in range(3)], -1)
    idx = np.argwhere(sel)[::37]
    rbf = RBFInterpolator(idx[:, ::-1].astype(np.float64), ms[idx[:, 0], idx[:, 1]], kernel='thin_plate_spline', smoothing=5e-3)
    hy, hx = np.where(hole); plate = ms.copy(); plate[hy, hx] = rbf(np.stack([hx, hy], 1).astype(np.float64))
    sm = np.stack([ndi.gaussian_filter(plate[..., k], 4.0) for k in range(3)], -1)
    wb = np.clip(1 - np.abs(Rr - R0) / 25, 0, 1)[..., None]; plate = (plate * (1 - wb) + sm * wb).astype(np.float32)
    # радиус по отклонению от пластины (края стекла, слабые)
    dev = np.abs(fr / np.maximum(plate, 1e-3) - 1).max(3)
    redge = max(np.percentile(Rr[dev[i] > .04], 99.9) for i in range(0, len(fr), 6))
    # общие для всех кадров таблицы «средний хроматизм исходника на глубине d»
    acc = np.zeros((2, NB)); cnt = np.zeros(NB)
    for i in range(0, len(fr), 8):
        T = s2l(fr[i]) / np.maximum(s2l(plate), 1e-4); lab = lin2lab(np.minimum(IVORY_LIN * T, 1.2))
        d = np.clip((LBG - lab[..., 0]) / (LBG - .30), 0, 1); m = (Rr < redge) & (dev[i] > .04)
        b = np.minimum((d[m] * NB).astype(int), NB - 1)
        acc[0] += np.bincount(b, lab[..., 1][m], NB); acc[1] += np.bincount(b, lab[..., 2][m], NB); cnt += np.bincount(b, minlength=NB)
    ok = cnt > 50; xs = np.arange(NB)
    ma = np.interp(xs, xs[ok], (acc[0][ok] / cnt[ok])); mb = np.interp(xs, xs[ok], (acc[1][ok] / cnt[ok]))
    crop = int(math.ceil(2 * (redge * sc + 80) / 16) * 16)
    cx, cy = c[0] * sc, c[1] * sc
    x0 = int(round(cx - crop / 2)); y0 = int(round(cy - crop / 2))
    assert 0 <= x0 and x0 + crop <= W and 0 <= y0 and y0 + crop <= H, 'кроп вышел за кадр'
    import cv2
    pu = cv2.resize(plate, (W, H), interpolation=cv2.INTER_CUBIC)[y0:y0 + crop, x0:x0 + crop].astype(np.float32)
    np.save(os.path.join(WORK, 'plate_crop.npy'), pu)
    geo = dict(W=W, H=H, N=N, crop=crop, x0=x0, y0=y0, cx=float(cx - x0), cy=float(cy - y0), r_edge=float(redge * sc), r_sat=float(rs * sc), ma=[float(v) for v in ma], mb=[float(v) for v in mb])
    json.dump(geo, open(os.path.join(WORK, 'geo.json'), 'w'))
    print(f'сфера: центр ({cx:.1f},{cy:.1f}) радиус по краю стекла {redge*sc:.0f}px; кроп {crop}×{crop} в родных пикселях, x0={x0} y0={y0}')

# ───────── 2. grade ─────────
def load_geo():
    g = json.load(open(os.path.join(WORK, 'geo.json'))); return g, np.load(os.path.join(WORK, 'plate_crop.npy'))

def grade_frame(rgb, plate, g, P, idx):
    import cv2
    f = rgb.astype(np.float32) / 255
    T = s2l(f) / np.maximum(s2l(plate), 1e-4)
    h, w = f.shape[:2]; yy, xx = np.mgrid[0:h, 0:w].astype(np.float32); r = np.hypot(xx - g['cx'], yy - g['cy'])
    T = T / np.median(T[r > g['r_edge'] + 70], 0)                     # поправка на дрейф яркости фона в конкретном кадре (~1%)
    C0 = np.minimum(IVORY_LIN * T, 1.2); lab = lin2lab(C0).astype(np.float32); L0, a0, b0 = lab[..., 0], lab[..., 1], lab[..., 2]
    DM = LBG - .30; d = np.clip(np.maximum(LBG - L0, 0) / DM, 0, 1)
    Ld = np.where(L0 < LBG, LBG - np.power(d, P['curve']) * P['depth'] * DM, L0)
    Ld = Ld + P['milk'] * np.maximum(LBG - Ld, 0)
    bins = np.minimum((d * NB).astype(np.int32), NB - 1)
    da = a0 - np.array(g['ma'], np.float32)[bins]; db = b0 - np.array(g['mb'], np.float32)[bins]
    # из исходной цветовой игры оставляем только ось «голубее ↔ теплее» (без зелёной/розовой составляющей — иначе стекло грязнеет)
    ux, uy = math.cos(math.radians(AXIS)), math.sin(math.radians(AXIS)); m = da * ux + db * uy; da, db = m * ux, m * uy
    st = stops_ab(P); xs = np.array([s[0] for s in st])
    a = np.interp(d, xs, [s[1] for s in st]) + P['keep'] * da; b = np.interp(d, xs, [s[2] for s in st]) + P['keep'] * db
    hi = np.clip((L0 - LBG) / (1 - LBG + 1e-6), 0, 1)
    a = a * (1 - hi) - .003 * hi; b = b * (1 - hi) - .008 * hi
    new = np.stack([Ld, a, b], -1).astype(np.float32)
    s = P['strength']; new = lab * (1 - s) + new * s                 # strength: 0 = исходный цвет, 1 = палитра
    # где кадр == фон — ровно ivory. Вес = (отличие от фона, сглаженное от шума) × (круг сферы с мягким краем)
    dev = cv2.GaussianBlur(np.abs(T - 1).max(-1), (0, 0), 1.5)
    wgt = (smooth(.035, .08, dev) * (1 - smooth(g['r_edge'] + 12, g['r_edge'] + 44, r)))[..., None]
    new = BASE * (1 - wgt) + new * wgt
    out = l2s(np.clip(lab2lin(new), 0, 1)) * 255
    rng = np.random.default_rng(idx)                                   # едва заметное зерно только на сфере — без бэндинга после 8 бит
    out = out + (rng.random((h, w, 1), np.float32) + rng.random((h, w, 1), np.float32) - 1) * .6 * wgt
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)

def grade(a):
    g, plate = load_geo(); P = {**PARAMS, **{k: v for k, v in dict(strength=a.strength, warm=a.warm, cool=a.cool, keep=a.keep).items() if v is not None}}
    c = g['crop']; mm = np.memmap(os.path.join(WORK, 'graded.u8'), np.uint8, 'r+' if os.path.exists(os.path.join(WORK, 'graded.u8')) else 'w+', shape=(g['N'], c, c, 3))
    i0, i1 = a.start, min(a.end, g['N'])
    vf = f"crop={c}:{c}:{g['x0']}:{g['y0']},scale=in_range=tv:out_range=pc:in_color_matrix=bt601,format=rgb24"
    fr = read_frames(a.src, c, c, vf, start=i0 / 24 if i0 else None, n=i1 - i0)
    for k in range(len(fr)): mm[i0 + k] = grade_frame(fr[k], plate, g, P, i0 + k)
    mm.flush(); print(f'кадры {i0}…{i0 + len(fr) - 1} готовы')

# ───────── 3. encode ─────────
def encode(a):
    g, _ = load_geo(); c, N, X = g['crop'], g['N'], a.xfade
    mm = np.memmap(os.path.join(WORK, 'graded.u8'), np.uint8, 'r', shape=(N, c, c, 3))
    out = a.out or os.path.join(OUT_DIR, 'hero-sphere.mp4'); L = min(N - X, a.limit or 10 ** 6)
    enc = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{c}x{c}', '-r', '24', '-i', '-',
           '-vf', 'scale=in_range=pc:out_range=tv:out_color_matrix=bt601:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p',
           '-c:v', 'libx264', '-preset', a.preset, '-tune', 'film', '-crf', str(a.crf), '-profile:v', 'high' if a.crf else 'high444', '-pix_fmt', 'yuv420p',
           '-x264-params', 'aq-mode=3:keyint=96:min-keyint=24', '-colorspace', 'smpte170m', '-color_primaries', 'bt709', '-color_trc', 'iec61966-2-1',
           '-movflags', '+faststart', '-an', out]
    p = subprocess.Popen(enc, stdin=subprocess.PIPE); first = None
    for k in range(L):
        if k < X:      # кроссфейд: хвост уходит, начало приходит; ролик стартует с продолжения последнего кадра цикла
            w = (k + 1) / (X + 1); w = w * w * (3 - 2 * w)
            fr = np.rint(mm[N - X + k].astype(np.float32) * (1 - w) + mm[k].astype(np.float32) * w).astype(np.uint8)
        else: fr = np.asarray(mm[k])
        if first is None: first = fr
        p.stdin.write(fr.tobytes())
    p.stdin.close(); assert p.wait() == 0
    from PIL import Image
    im = Image.fromarray(first)
    if not a.out: im.save(os.path.join(OUT_DIR, 'hero-sphere-poster.webp'), 'WEBP', quality=a.poster_q, method=6)
    im.save(os.path.join(WORK, 'poster_full.png'))
    print(f'{out}: {os.path.getsize(out)/1e6:.2f} МБ, {L} кадров ({L/24:.2f} с), {c}×{c}')

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['analyze', 'grade', 'encode', 'all']); ap.add_argument('start', nargs='?', type=int, default=0); ap.add_argument('end', nargs='?', type=int, default=10 ** 6)
    ap.add_argument('--src', default=SRC_DEFAULT)
    for k in ('strength', 'warm', 'cool', 'keep'): ap.add_argument('--' + k, type=float)
    ap.add_argument('--xfade', type=int, default=24); ap.add_argument('--crf', type=int, default=15); ap.add_argument('--preset', default='slow'); ap.add_argument('--poster-q', type=int, default=92); ap.add_argument('--out'); ap.add_argument('--limit', type=int)
    a = ap.parse_args()
    if a.step in ('analyze', 'all'): analyze(a)
    if a.step in ('grade', 'all'):
        n = json.load(open(os.path.join(WORK, 'geo.json')))['N']
        if a.step == 'all':
            for s in range(0, n, 60): a.start, a.end = s, s + 60; grade(a)
        else: grade(a)
    if a.step in ('encode', 'all'): encode(a)
