"""리플렛 뒷면 QR 코드(SVG) 만들기.

segno 가 필요하다: pip install segno
python docs/leaflet/gen_qr.py
"""
from pathlib import Path

import segno

HERE = Path(__file__).resolve().parent

QRS = {
    "qr-portal.svg": "https://udjschool.ggm.kr/school-account-request",
    "qr-readyhae.svg": "https://readyhae.ggm.kr/apply",
    "qr-diary.svg": "https://diary.ggm.kr/",
}

for name, url in QRS.items():
    qr = segno.make(url, error="m")
    qr.save(HERE / name, kind="svg", scale=4, border=0, dark="#1a1a1a", xmldecl=False, svgns=True)
    print(name, url)
