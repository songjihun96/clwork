"""PDF 각 쪽을 PNG로 그려 디자인을 검수합니다.

사용법:  python render_pages.py <pdf 경로> <저장 폴더> [dpi]
필요:    pip install pypdfium2
"""
import sys
from pathlib import Path

import pypdfium2 as pdfium

pdf_path = Path(sys.argv[1])
out_dir = Path(sys.argv[2])
dpi = int(sys.argv[3]) if len(sys.argv) > 3 else 110
out_dir.mkdir(parents=True, exist_ok=True)

pdf = pdfium.PdfDocument(str(pdf_path))
for i in range(len(pdf)):
    img = pdf[i].render(scale=dpi / 72).to_pil()
    img.save(out_dir / f"page_{i + 1:02d}.png")
print(f"{len(pdf)}쪽을 {out_dir} 에 저장했습니다.")
