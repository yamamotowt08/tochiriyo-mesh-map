"""国土数値情報「土地利用細分メッシュ（令和3年度）」を全国分ダウンロードして、
地図で使う軽い形（data/*.js）に作り直す。

    python3 make_data.py            （全部ダウンロードし直す）
    python3 make_data.py --resume   （途中で止まったとき。data/ にある区画は飛ばす）

- 1 区画（1次メッシュ・約 80km 四方）ごとに、100m メッシュ 800×800 マスの「種類の番号」を
  zlib で縮めて base64 にし、data/5134.js のような小さな JS にする（ファイルを開いても動くように JS にしている）。
- 広く見るとき用に、1km ごとに一番多い種類だけを集めた data/overview.js も作る。
- 形のデータ（.shp）は使わない。メッシュコードから位置が決まるので、.dbf の表だけ読む。
- ダウンロードした zip は作り直したらすぐ消す（全部で約 1.7GB あるため）。
"""
import base64
import concurrent.futures
import json
import pathlib
import re
import sys
import tempfile
import time
import urllib.request
import zipfile
import zlib

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / 'data'
SITE = 'https://nlftp.mlit.go.jp'
LIST_PAGE = SITE + '/ksj/gml/datalist/KsjTmplt-L03-b-2021.html'
YEAR = '21'

# 土地利用種別コード → 地図で使う番号（0 はデータなし）。順番は src の KINDS と同じにする
CODES = {b'0100': 1, b'0200': 2, b'0500': 3, b'0600': 4, b'0700': 5, b'0901': 6,
         b'0902': 7, b'1000': 8, b'1100': 9, b'1400': 10, b'1500': 11, b'1600': 12}
WORKERS = 8  # サーバーは 1 本あたり約 100KB/秒に絞っているので、同時に何本か落とす
N = 800  # 1 区画は 100m メッシュが 800×800
OV = 80  # 広く見る用は 1km（10×10 マスを 1 つに）


def file_list():
    html = urllib.request.urlopen(LIST_PAGE, timeout=60).read().decode('utf-8', 'ignore')
    found = re.findall(r"DownLd\('([0-9.]+)MB','L03-b-%s_(\d{4})-jgd2011_GML\.zip', *'([^']+)'" % YEAR, html)
    files = {code: (float(mb), path) for mb, code, path in found}
    return dict(sorted(files.items()))


def read_grid(zip_path, code):
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.lower().endswith('.dbf'))
        f = z.read(name)
    n = int.from_bytes(f[4:8], 'little')
    hl = int.from_bytes(f[8:10], 'little')
    rl = int.from_bytes(f[10:12], 'little')
    rec = np.frombuffer(f, dtype=np.uint8, count=n * rl, offset=hl).reshape(n, rl)
    rec = rec[rec[:, 0] != ord('*')]  # 消された行は使わない
    mesh = rec[:, 1:11].astype(np.int32) - 48
    if not (mesh[:, :4] == np.array([int(c) for c in code])).all():
        raise SystemExit(f'{code}: 区画の番号が合わない行がある')
    # メッシュコード 10 桁 = 1次(4) 2次の縦・横 3次の縦・横 100m の縦・横（縦は南から数える）
    row = mesh[:, 4] * 100 + mesh[:, 6] * 10 + mesh[:, 8]
    col = mesh[:, 5] * 100 + mesh[:, 7] * 10 + mesh[:, 9]
    kind = rec[:, 11:15].copy().view('S4').ravel()
    cls = np.zeros(len(rec), np.uint8)
    for k, v in CODES.items():
        cls[kind == k] = v
    unknown = set(kind[cls == 0]) - {b'0000'}
    if unknown:
        raise SystemExit(f'{code}: 知らない種類コード {sorted(unknown)}')
    grid = np.zeros((N, N), np.uint8)
    grid[N - 1 - row, col] = cls  # 上を北にする
    return grid


def overview(grid):
    s = N // OV
    blocks = grid.reshape(OV, s, OV, s).transpose(0, 2, 1, 3).reshape(OV * OV, s * s)
    counts = np.stack([(blocks == c).sum(1) for c in range(13)], 1)
    counts[:, 0] = 0  # データのあるマスを優先
    ov = counts.argmax(1).astype(np.uint8)
    ov[counts.sum(1) == 0] = 0
    return ov.reshape(OV, OV)


def pack(a):
    return base64.b64encode(zlib.compress(a.tobytes(), 9)).decode('ascii')


def one(code, path, work):
    zip_path = work / f'{code}.zip'
    for tries in range(4):
        try:
            with urllib.request.urlopen(SITE + path, timeout=300) as r, open(zip_path, 'wb') as w:
                while chunk := r.read(1 << 20):
                    w.write(chunk)
            grid = read_grid(zip_path, code)
            break
        except (OSError, zipfile.BadZipFile) as e:
            if tries == 3:
                raise
            print(f'  {code} もう一度（{e}）', flush=True)
            time.sleep(5 * (tries + 1))
        finally:
            zip_path.unlink(missing_ok=True)
    (OUT / f'{code}.js').write_text(f"luPut('{code}','{pack(grid)}');\n", encoding='ascii')
    return code, overview(grid), int((grid > 0).sum())


def from_js(code):
    """前に作った data/xxxx.js から読み直す（--resume のとき）"""
    b64 = re.search(r"'([^']+)'\);", (OUT / f'{code}.js').read_text(encoding='ascii')).group(1)
    grid = np.frombuffer(zlib.decompress(base64.b64decode(b64)), np.uint8).reshape(N, N)
    return code, overview(grid), int((grid > 0).sum())


def main():
    resume = '--resume' in sys.argv
    OUT.mkdir(exist_ok=True)
    files = file_list()
    if len(files) < 150:
        raise SystemExit(f'ファイルの一覧が少なすぎる（{len(files)} 個）。ページの形が変わったかも')
    print(f'{len(files)} 区画、合計 {sum(mb for mb, _ in files.values()):.0f} MB', flush=True)
    ovs, cells = {}, {}
    with tempfile.TemporaryDirectory() as tmp, concurrent.futures.ThreadPoolExecutor(WORKERS) as ex:
        jobs = [ex.submit(from_js, code) if resume and (OUT / f'{code}.js').exists()
                else ex.submit(one, code, path, pathlib.Path(tmp))
                for code, (_, path) in files.items()]
        for i, job in enumerate(concurrent.futures.as_completed(jobs), 1):
            code, ov, n = job.result()
            ovs[code], cells[code] = ov, n
            print(f'[{i}/{len(files)}] {code} {n:,} マス', flush=True)
    # 全部そろってから書く（途中で止まったときに古い一覧と混ざらないように）
    data = {code: pack(ovs[code]) for code in sorted(ovs)}
    (OUT / 'overview.js').write_text('luOverview(' + json.dumps(data) + ');\n', encoding='ascii')
    for old in OUT.glob('*.js'):
        if old.stem not in files and old.name != 'overview.js':
            old.unlink()
    total = sum(p.stat().st_size for p in OUT.glob('*.js'))
    print(f'できた: {len(ovs)} 区画、{sum(cells.values()):,} マス、data/ 合計 {total / 1024 / 1024:.1f} MB')


if __name__ == '__main__':
    sys.exit(main())
