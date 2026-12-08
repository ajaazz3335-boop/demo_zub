"""Сборка dist/emal.html: один самодостаточный файл (шрифты и изображения встроены).
Запуск: pip install pillow && python build.py"""
import json, base64, io, glob, os, re, html, urllib.parse, unicodedata as U
from PIL import Image, ImageChops
R = os.path.dirname(os.path.abspath(__file__))
N = lambda x: U.normalize('NFC', x)
def _sides(mask, W, H, band=3, share=.06):
    """Какие стороны исходного кадра пересекает содержимое (картинка обрезана по краю PNG)."""
    out = {}
    for k, box in {'L': (0, 0, band, H), 'R': (W - band, 0, W, H), 'T': (0, 0, W, band), 'B': (0, H - band, W, H)}.items():
        part = mask.crop(box); n = part.size[0] * part.size[1]
        out[k] = sum(part.histogram()[255:]) / n > share
    return out
def _ramp(W, H, sides, fw):
    """Маска-растушёвка: плавно гасит альфу у тех краёв, где содержимое обрезано."""
    m = Image.new('L', (W, H), 255); g = Image.linear_gradient('L')  # 0 сверху -> 255 снизу
    for k, on in sides.items():
        if not on: continue
        if k in 'TB':
            s = g.resize((W, fw)); s = s if k == 'T' else s.transpose(Image.FLIP_TOP_BOTTOM)
            box = (0, 0) if k == 'T' else (0, H - fw)
        else:
            s = g.rotate(90, expand=True).resize((fw, H))  # 0 слева -> 255 справа
            s = s if k == 'L' else s.transpose(Image.FLIP_LEFT_RIGHT); box = (0, 0) if k == 'L' else (W - fw, 0)
        strip = Image.new('L', (W, H), 255); strip.paste(s, box); m = ImageChops.darker(m, strip)
    return m
def webp(path, maxs, q, pad=.07):
    """Нормализация услуги: обрезка по содержимому, единое поле, мягкий край там, где кадр обрезан."""
    im = Image.open(path).convert('RGBA'); W, H = im.size; a = im.getchannel('A')
    if sum(a.histogram()[:250]) / (W * H) > .02:            # есть прозрачность -> содержимое по альфе
        mask = a.point(lambda v: 255 if v > 14 else 0)
    else:                                                   # непрозрачный рендер -> содержимое = не белое (фон гасит multiply)
        r, g, b = im.convert('RGB').split()
        mask = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda v: 255 if v < 238 else 0)
    sides = _sides(mask, W, H)                              # до обрезки: где содержимое упирается в край исходного PNG
    bb = mask.getbbox() or (0, 0, W, H); im = im.crop(bb); W, H = im.size; fw = max(8, int(min(W, H) * .1))
    if any(sides.values()):
        al = ImageChops.multiply(im.getchannel('A'), _ramp(W, H, sides, fw)); im.putalpha(al)
    m = int(max(W, H) * pad); cv = Image.new('RGBA', (W + 2 * m, H + 2 * m), (0, 0, 0, 0)); cv.paste(im, (m, m)); im = cv
    im.thumbnail((maxs, maxs), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, 'WEBP', quality=q, method=6)
    webp.log.append((os.path.basename(path)[:26], ''.join(k for k, v in sides.items() if v) or '-', im.size))
    return 'data:image/webp;base64,' + base64.b64encode(b.getvalue()).decode()
webp.log = []
load = lambda n: json.load(open(os.path.join(R, 'data', n), encoding='utf-8'))
IMG = {}
REAL = {N(os.path.basename(f)): f for f in glob.glob(os.path.join(R, 'public/images/services/*.png'))}
cat = load('catalog.json')
for c in cat['categories']:
    for s in c['services']:
        IMG[N(s['image'])] = webp(REAL[N(os.path.basename(s['image']))], 640, 82)
site = load('site.json')
NAME = site.get('name', 'DENTAL'); DEMO = bool(site.get('demo', True)); ADDR = site.get('address', {}); X = lambda v: html.escape(str(v), quote=True)
data = {'catalog': cat, 'faq': load('faq.json'), 'site': {'endpoint': site.get('endpoint', ''), 'phone': site['phone'], 'name': NAME, 'demo': DEMO, 'social': site.get('social', {})}}
font = lambda w: 'data:font/woff2;base64,' + base64.b64encode(open(os.path.join(R, f'public/fonts/manrope-{w}.woff2'), 'rb').read()).decode()
t = open(os.path.join(R, 'src/template.html'), encoding='utf-8').read()
# ── демо-пометки: <!--demo-->…<!--/demo--> остаются при demo:true и вырезаются при demo:false
t = re.sub(r'<!--demo-->(.*?)<!--/demo-->', (lambda m: m.group(1)) if DEMO else (lambda m: ''), t, flags=re.S)
# ── контакты из site.json
lines = ADDR.get('lines') or []
hours = ''.join(f'<div><span>{X(h["label"])}</span><b>{X(h["value"])}</b></div>' for h in site.get('hours', []))
MAP = ADDR.get('mapUrl', '').strip()
ICON_ADR = '<svg class="i" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7 10 10M17 7v10H7"/></svg>'
maplink = f'<a class="arr" target="_blank" rel="noopener noreferrer" href="{X(MAP)}">Открыть на карте {ICON_ADR}</a>' if MAP else ''
fmap = (f'<a href="{X(MAP)}" target="_blank" rel="noopener noreferrer" aria-label="Открыть на карте" title="Открыть на карте"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg></a>') if MAP else ''
# ── SEO: демо не индексируем; для рабочей версии — schema.org Dentist
jsonld = ''
if not DEMO:
    ld = {'@context': 'https://schema.org', '@type': 'Dentist', 'name': NAME, 'telephone': site['phone']['tel']}
    if lines: ld['address'] = {'@type': 'PostalAddress', 'streetAddress': ', '.join(lines)}
    if hours and site.get('hours'): ld['openingHours'] = [f'{h["label"]}: {h["value"]}' for h in site['hours']]
    jsonld = '<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace('</', '<\\/') + '</script>'
_pt = open(os.path.join(R, 'public/favicon-mark.path'), encoding='utf-8').read().strip()
favicon = 'data:image/svg+xml,' + urllib.parse.quote(f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='10' fill='#111C2B'/><path d='{_pt}' fill='#B99A68'/></svg>")
for k, v in {'__ROBOTS__': 'noindex, nofollow' if DEMO else 'index, follow', '__FAVICON__': favicon, '__JSONLD__': jsonld, '__ADDR__': '<br>'.join(X(l) for l in lines), '__HOURS__': hours, '__MAPLINK__': maplink, '__FMAP__': fmap}.items():
    t = t.replace(k, v)
t = t.replace('__TEL__', site['phone']['tel']).replace('__PHONE__', site['phone']['display']).replace('__NAME__', X(NAME))
t = t.replace('__DATA__', json.dumps(data, ensure_ascii=False)).replace('__IMG__', json.dumps(IMG, ensure_ascii=False))
for w in (400, 500, 800): t = t.replace(f'__F{w}__', font(w))
b64 = lambda p, m: f'data:{m};base64,' + base64.b64encode(open(os.path.join(R, p), 'rb').read()).decode()
for k, f in {'IL4':'inter-latin-400','IL5':'inter-latin-500','IC4':'inter-cyrillic-400','IC5':'inter-cyrillic-500','FU8':'fustat-latin-800'}.items():
    t = t.replace(f'__{k}__', b64(f'public/fonts/{f}-normal.woff2', 'font/woff2'))
t = t.replace('__CAV__', b64('public/fonts/caveat-600.woff2', 'font/woff2'))
t = t.replace('__FPOSTER__', b64('public/video/footer-poster.webp', 'image/webp')).replace('__FVIDEO__', b64('public/video/footer-ambient.mp4', 'video/mp4'))
# hero: видео «стеклянная сфера». По умолчанию — отдельный файл рядом со страницей (dist/video/hero-sphere.mp4: страница ~2 МБ, видео стримится, постер уже внутри).
# python build.py --inline-video — всё в одном файле (для публикации артефактом / отправки одним файлом; страница вырастает на размер видео ×1.33).
import shutil, sys
INLINE = '--inline-video' in sys.argv or bool(os.environ.get('INLINE_VIDEO'))
t = t.replace('__POSTER__', b64('public/video/hero-sphere-poster.webp', 'image/webp'))
if INLINE:
    t = t.replace('__VIDEO__', b64('public/video/hero-sphere.mp4', 'video/mp4'))
else:
    os.makedirs(os.path.join(R, 'dist/video'), exist_ok=True); shutil.copy(os.path.join(R, 'public/video/hero-sphere.mp4'), os.path.join(R, 'dist/video/hero-sphere.mp4'))
    t = t.replace('__VIDEO__', 'video/hero-sphere.mp4')
left = re.findall(r'(?<![A-Za-z0-9+/=_])__[A-Z0-9]{2,8}__(?![A-Za-z0-9+/=_])', t)
assert not left, f'не заменены плейсхолдеры: {sorted(set(left))}'
out = os.path.join(R, 'dist/emal-single.html' if INLINE else 'dist/emal.html'); open(out, 'w', encoding='utf-8').write(t)
if os.environ.get('IMGLOG'):
    for r in webp.log: print(r)
print(f'{out}: {len(t)/1e6:.2f} MB, {len(IMG)} images')
