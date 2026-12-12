// 리플렛 HTML → 인쇄용 PDF(A4 가로 2쪽) + 미리보기 PNG
// node docs/leaflet/build.mjs
// playwright-core 는 video/src/node_modules 것을 쓰고, 브라우저는 이 PC 의 Edge 를 쓴다.
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.resolve(here, '../../video/src/package.json'));
const { chromium } = require('playwright-core');

const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const src = pathToFileURL(path.join(here, 'school_leaflet.html')).href;

const browser = await chromium.launch({ executablePath: EDGE });
const page = await browser.newPage({ viewport: { width: 1123, height: 794 }, deviceScaleFactor: 2.5 });
await page.goto(src, { waitUntil: 'networkidle' });
await page.evaluate(() => document.fonts.ready);
const fontOk = await page.evaluate(() => document.fonts.check('700 12px Pretendard'));
console.log('Pretendard loaded:', fontOk);

// 넘치는 면 찾기(내용이 면 높이를 넘으면 경고)
const overflow = await page.evaluate(() => [...document.querySelectorAll('.panel')].map((p, i) => {
  const body = p.querySelector('.svc-body') || p;
  return { i, scroll: body.scrollHeight, client: body.clientHeight };
}).filter(x => x.scroll > x.client + 1));
console.log('overflow panels:', JSON.stringify(overflow));

await page.pdf({ path: path.join(here, '학교안내_리플렛_3단.pdf'), preferCSSPageSize: true, printBackground: true });

await page.emulateMedia({ media: 'print' });
const sheets = await page.$$('.sheet');
const names = ['미리보기_1_바깥면.png', '미리보기_2_안쪽면.png'];
for (let i = 0; i < sheets.length; i++) {
  await sheets[i].screenshot({ path: path.join(here, names[i]) });
}
await browser.close();
console.log('done');
