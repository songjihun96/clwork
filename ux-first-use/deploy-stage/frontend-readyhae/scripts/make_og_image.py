"""미리보기 카드 이미지(public/og-image.png, 1200×630) 만들기.

    python scripts/make_og_image.py

카카오톡·네이버·페이스북은 SVG 를 미리보기로 못 쓰므로 PNG 로 만든다. 색은 사이트와 같다(남색·노랑).
글꼴은 윈도 기본 '맑은 고딕 굵게'를 쓴다(다른 PC 에서는 FONT 경로를 바꾼다).
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "public" / "og-image.png"
FONT = "C:/Windows/Fonts/malgunbd.ttf"
FONT_R = "C:/Windows/Fonts/malgun.ttf"
NAVY, YELLOW, WHITE, SOFT = (28, 43, 79), (244, 180, 0), (255, 255, 255), (196, 204, 222)

img = Image.new("RGB", (1200, 630), NAVY)
d = ImageDraw.Draw(img)
logo = ImageFont.truetype(FONT, 120)
title = ImageFont.truetype(FONT, 54)
sub = ImageFont.truetype(FONT_R, 30)

# 로고 + 아래 노란 줄(사이트와 같은 모양)
x, y = 80, 70
d.text((x, y), "준비해", font=logo, fill=YELLOW)
lw = d.textlength("준비해", font=logo)
d.rectangle([x, y + 150, x + lw, y + 162], fill=YELLOW)

d.text((x, 290), "입학을 준비하고", font=title, fill=WHITE)
d.text((x, 362), "3년간의 학교생활도 계획해요!", font=title, fill=WHITE)
d.text((x, 470), "특성화고·마이스터고 예비 신입생 · 전공 기초 공부 · 3년 플랜", font=sub, fill=SOFT)
d.text((x, 540), "readyhae.ggm.kr", font=sub, fill=YELLOW)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, optimize=True)
print(OUT, OUT.stat().st_size, "bytes")
