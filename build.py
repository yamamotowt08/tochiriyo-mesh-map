"""src/土地利用メッシュ地図.html の Leaflet（cdnjs から読むもの）を vendor/ の中身に置き換えて、
いちばん上の index.html（公開ページ）を作る。あわせて、ファイルで使う人向けに
dist/tochiriyo-mesh-map-html.zip（index.html ＋ data フォルダ）を作る。
EXE 版は build_app.py（この build.py も中で動かす）。

    python3 build.py

データ（data/*.js）を作り直すときは先に python3 make_data.py。
"""
import hashlib
import pathlib
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
NAME = '土地利用メッシュ地図.html'
CDN = 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4'


def vendor(name):
    # </script> がそのまま入っていると HTML が途中で切れるので逃がす
    return (HERE / 'vendor' / name).read_text(encoding='utf-8').replace('</script', '<\\/script')


def replace_once(html, old, new):
    if html.count(old) != 1:
        raise SystemExit(f'置き換える所が見つからない: {old[:80]}')
    return html.replace(old, new)


html = (HERE / 'src' / NAME).read_text(encoding='utf-8')
html = replace_once(html, f'<link rel="stylesheet" href="{CDN}/leaflet.min.css">',
                    '<style>\n' + vendor('leaflet.css') + '\n</style>')
html = replace_once(html, f'<script src="{CDN}/leaflet.min.js"></script>',
                    '<script>\n' + vendor('leaflet.js') + '\n</script>')
# data を作り直したら番号が変わり、見る人のブラウザに残った古いデータを使わなくなる
ov = HERE / 'data' / 'overview.js'
ver = hashlib.sha1(ov.read_bytes()).hexdigest()[:8] if ov.exists() else 'dev'
html = replace_once(html, "const DATA_VER = 'dev';", f"const DATA_VER = '{ver}';")

index = HERE / 'index.html'
index.write_text(html, encoding='utf-8')
print(index)

data = sorted((HERE / 'data').glob('*.js'))
if len(data) < 150 or not (HERE / 'data' / 'overview.js').exists():
    raise SystemExit(f'data/ がそろっていない（{len(data)} 個）。先に python3 make_data.py')
out = HERE / 'dist' / 'tochiriyo-mesh-map-html.zip'
out.parent.mkdir(exist_ok=True)
# リリースは日本語のファイル名が使えないので、zip の中も英数字の名前にしておく
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    z.write(index, 'tochiriyo-mesh-map/index.html')
    z.write(HERE / 'vendor' / 'THIRD_PARTY_LICENSES.txt', 'tochiriyo-mesh-map/THIRD_PARTY_LICENSES.txt')
    for p in data:
        z.write(p, f'tochiriyo-mesh-map/data/{p.name}')
print(f'{out}  {out.stat().st_size / 1024 / 1024:.1f} MB（data {len(data)} 個）')
