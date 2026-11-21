"""검색 엔진 등록용 정보를 화면 파일에 채운다(네이버 서치어드바이저·구글 서치 콘솔).

  python3 /srv/lms/deploy/site_meta.py /srv/lms

backend/.env 에서 읽는 값
  PUBLIC_BASE_URL       https://udlms.ggm.kr          (사이트 주소)
  PORTAL_TITLE          온라인 학습                     (검색 결과 제목)
  SITE_DESCRIPTION      검색 결과에 나오는 설명(비우면 기본 문구)
  SITE_VERIFY_GOOGLE    구글 서치 콘솔 'HTML 태그' 방식의 content 값
  SITE_VERIFY_NAVER     네이버 서치어드바이저 'HTML 태그' 방식의 content 값
  (두 소유 확인 코드는 deploy/site.env 에 들어 있어 .env 에 따로 적지 않아도 된다)

하는 일: frontend/dist/index.html 의 제목·설명·주소(canonical·og)·소유 확인 태그를 바꾸고,
robots.txt·sitemap.xml 을 실제 주소와 오늘 날짜로 다시 쓴다. 배포(setup-server.sh)할 때마다 자동으로 돈다.
.env 를 고친 뒤에는 이것만 다시 실행하면 된다(서비스 재시작 필요 없음).
"""

import datetime
import html
import re
import sys
from pathlib import Path


def read_env(path: Path) -> dict:
    out = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.split(" #", 1)[0].strip().strip('"').strip("'")
    return out


def main(app: Path) -> None:
    # deploy/site.env(배포 파일에 든 기본값) 위에 서버 backend/.env 의 값을 덮는다
    env = {**read_env(app / "deploy" / "site.env"), **{k: v for k, v in read_env(app / "backend" / ".env").items() if v}}
    base = (env.get("PUBLIC_BASE_URL") or "").rstrip("/")
    if not base.startswith("http"):
        print("PUBLIC_BASE_URL 이 없어 검색 정보를 채우지 않았습니다.")
        return
    title = env.get("PORTAL_TITLE") or "온라인 학습"
    desc = env.get("SITE_DESCRIPTION") or "기관별 온라인 교육 플랫폼 — 동영상 강의, 학습 진도, 시험·과제, 학습 기록을 한곳에서."
    dist = app / "frontend" / "dist"
    idx = dist / "index.html"
    s = idx.read_text(encoding="utf-8")
    t, d = html.escape(title, quote=True), html.escape(desc, quote=True)
    s = re.sub(r"<title>.*?</title>", f"<title>{t}</title>", s, count=1, flags=re.S)
    s = re.sub(r'(<meta name="description" content=")[^"]*(")', rf"\g<1>{d}\g<2>", s, count=1)
    s = re.sub(r'(<meta property="og:title" content=")[^"]*(")', rf"\g<1>{t}\g<2>", s, count=1)
    s = re.sub(r'(<meta property="og:description" content=")[^"]*(")', rf"\g<1>{d}\g<2>", s, count=1)
    s = re.sub(r"(<noscript><h1>).*?(</h1>)", rf"\g<1>{t}\g<2>", s, count=1, flags=re.S)
    extra = [f'<link rel="canonical" href="{base}/" />',
             f'<meta property="og:url" content="{base}/" />',
             f'<meta property="og:site_name" content="{t}" />',
             f'<meta property="og:image" content="{base}/icon-512.png" />']
    for name, key in (("google-site-verification", "SITE_VERIFY_GOOGLE"), ("naver-site-verification", "SITE_VERIFY_NAVER")):
        val = env.get(key, "")
        # 화면에서 태그 전체를 복사해 붙여 넣은 경우도 content 값만 꺼낸다
        m = re.search(r'content="([^"]+)"', val)
        val = m.group(1) if m else val
        if val:
            extra.append(f'<meta name="{name}" content="{html.escape(val, quote=True)}" />')
    marker = re.search(r"<!-- site-meta:.*?-->", s, flags=re.S)
    block = "\n    ".join(extra)
    if marker:
        s = s[:marker.start()] + "<!-- site-meta -->\n    " + block + s[marker.end():]
    else:   # 이미 한 번 채운 파일이면 앞서 넣은 줄을 바꾼다
        s = re.sub(r"<!-- site-meta -->.*?(?=\n\s*<link rel=\"manifest\"|\n\s*</head>)", "<!-- site-meta -->\n    " + block, s, count=1, flags=re.S)
    idx.write_text(s, encoding="utf-8")

    today = datetime.date.today().isoformat()
    (dist / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"  <url><loc>{base}/</loc><lastmod>{today}</lastmod><changefreq>weekly</changefreq><priority>1.0</priority></url>\n"
        f"  <url><loc>{base}/terms</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.3</priority></url>\n"
        f"  <url><loc>{base}/privacy</loc><lastmod>{today}</lastmod><changefreq>monthly</changefreq><priority>0.3</priority></url>\n"
        "</urlset>\n", encoding="utf-8")
    robots = (dist / "robots.txt").read_text(encoding="utf-8")
    robots = re.sub(r"(?m)^Sitemap:.*$", f"Sitemap: {base}/sitemap.xml", robots)
    (dist / "robots.txt").write_text(robots, encoding="utf-8")
    ok = [k for k in ("SITE_VERIFY_GOOGLE", "SITE_VERIFY_NAVER") if env.get(k)]
    print(f"검색 정보 채움: {base}  (소유 확인 태그: {', '.join(ok) or '아직 없음'})")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/srv/lms"))
