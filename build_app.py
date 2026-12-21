#!/usr/bin/env python3
"""Windows 用のアプリ（EXE 1 つ）と、HTML 版を作る。

    PATH=$HOME/.dotnet:$PATH python3 build_app.py

1. build.py で HTML 版（公開ページの index.html・dist/tochiriyo-mesh-map-html.zip）を作る
2. app/ の起動アプリ（.NET Framework 4.8 + WebView2）をビルドする。地図の画面（index.html）・
   全国のデータ（data/*.js）・WebView2 の DLL は EXE の中に入る
3. dist/ に 土地利用メッシュ地図.exe と、EXE・部品の利用条件を入れた TochiriyoMeshMap.zip を作る。
   GitHub のリリースには日本語のファイル名を置けないので、配るのは ZIP（名前は英数字）にする

データ（data/*.js）を作り直すときは先に python3 make_data.py。
"""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXE = HERE / 'app' / 'bin' / 'Release' / 'net48' / 'TochiriyoMeshMap.exe'
DIST = HERE / 'dist'
APP_NAME = '土地利用メッシュ地図.exe'
ZIP_NAME = 'TochiriyoMeshMap.zip'


class ShiftJisName(zipfile.ZipInfo):
    """ZIP の中の日本語のファイル名を Shift_JIS で書く。
    日本語の Windows のエクスプローラーで展開しても、名前が文字化けしないように。"""
    def _encodeFilenameFlags(self):
        return self.filename.encode('cp932'), self.flag_bits & ~0x800


def run(cmd, cwd):
    print('>', ' '.join(cmd))
    subprocess.run(cmd, cwd=cwd, check=True)


run([sys.executable, 'build.py'], HERE)
run(['dotnet', 'build', '-c', 'Release', '--nologo'], HERE / 'app')

DIST.mkdir(exist_ok=True)
shutil.copy2(EXE, DIST / APP_NAME)
files = [(EXE, APP_NAME), (HERE / 'vendor' / 'THIRD_PARTY_LICENSES.txt', 'THIRD_PARTY_LICENSES.txt')]
with zipfile.ZipFile(DIST / ZIP_NAME, 'w') as z:
    for src, name in files:
        info = ShiftJisName.from_file(src, name)
        info.compress_type = zipfile.ZIP_DEFLATED
        with open(src, 'rb') as f:
            z.writestr(info, f.read())
for name in (APP_NAME, ZIP_NAME):
    print(f'dist/{name} を作りました（{(DIST / name).stat().st_size / 1024 / 1024:.1f} MB）')
