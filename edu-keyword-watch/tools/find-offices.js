// 시도교육청 메인에서 교육지원청 링크를 모은다.
const cheerio = require('cheerio');
const fs = require('fs');
const UA = { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36' };
const mains = {
  서울: 'https://www.sen.go.kr/sen/index.do', 부산: 'https://www.pen.go.kr/main/main.do', 인천: 'https://www.ice.go.kr/ice/main.do',
  전남광주: 'https://www.jge.go.kr/main/main.do', 대전: 'https://www.dje.go.kr/main.do', 울산: 'https://use.go.kr/use/index.do',
  경기: 'https://www.goe.go.kr/goe/main.do', 강원: 'https://www.gwe.go.kr/main/index.do', 충북: 'https://www.cbe.go.kr/cbe/main.do',
  충남: 'https://www.cne.go.kr/cne/main.do', 전북: 'https://www.jbe.go.kr/index.jbe', 경북: 'https://www.gbe.kr/main/main.do',
  경남: 'https://www.gne.go.kr/gne/index.do', 제주: 'https://www.jje.go.kr/index.jje', 대구: 'https://www.dge.go.kr/main/main.do',
};
(async () => {
  const out = {};
  for (const [k, u] of Object.entries(mains)) {
    try {
      const r = await fetch(u, { headers: UA });
      const $ = cheerio.load(await r.text());
      const m = new Map();
      $('a, option').each((_, el) => {
        const t = $(el).text().replace(/\s+/g, ' ').trim();
        const h = $(el).attr('href') || $(el).attr('value') || '';
        if (/교육지원청$/.test(t) && t.length < 20 && /^https?:|^\//.test(h)) m.set(t, new URL(h, r.url).href);
      });
      out[k] = Object.fromEntries(m);
      console.log(k, m.size);
    } catch (e) { console.log(k, 'ERR', e.message); }
  }
  fs.writeFileSync('tools/offices.json', JSON.stringify(out, null, 1));
})();
