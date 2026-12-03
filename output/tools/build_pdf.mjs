// HTML 원본 → PDF 만들기 (Chromium/Edge + playwright-core)
// 사용법:  cd output/tools && npm install && node build_pdf.mjs
// 브라우저 경로를 바꾸려면 환경변수 CHROME_PATH 를 지정하세요.
import { chromium } from "playwright-core";
import { existsSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(here, "..");
const name = "6시간_AI_앱웹사이트_개발_교육_커리큘럼";
const htmlPath = path.join(outDir, `${name}.html`);
const pdfPath = path.join(outDir, `${name}.pdf`);

const candidates = [
  process.env.CHROME_PATH,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/usr/bin/chromium", "/usr/bin/google-chrome",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
].filter(Boolean);
const executablePath = candidates.find((p) => existsSync(p));
if (!executablePath) throw new Error("Chrome 또는 Edge 를 찾지 못했습니다. CHROME_PATH 를 지정하세요.");

const browser = await chromium.launch({ executablePath, headless: true });
const page = await browser.newPage();
await page.goto(pathToFileURL(htmlPath).href, { waitUntil: "networkidle" });
await page.emulateMedia({ media: "print" });
await page.evaluate(() => document.fonts.ready);

// 레이아웃 점검: 각 쪽의 본문이 넘치지 않는지, 한글 폰트가 실제로 쓰였는지
const report = await page.evaluate(() => {
  const issues = [];
  const pages = [...document.querySelectorAll(".page")];
  pages.forEach((pg, i) => {
    const box = pg.querySelector(".content") || pg;
    if (box.scrollHeight > box.clientHeight + 1)
      issues.push(`p${i + 1}: 본문이 ${box.scrollHeight - box.clientHeight}px 넘침`);
    if (box.scrollWidth > box.clientWidth + 1)
      issues.push(`p${i + 1}: 가로로 ${box.scrollWidth - box.clientWidth}px 넘침`);
    const limit = pg.getBoundingClientRect();
    box.querySelectorAll("*").forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.width && (r.right > limit.right - 40 || r.bottom > limit.bottom - 40) && !el.closest(".cover"))
        issues.push(`p${i + 1}: 여백 침범 <${el.tagName.toLowerCase()} class="${el.className}">`);
    });
  });
  const fontOk = document.fonts.check('12px "Noto Sans KR"', "가나다");
  return { pages: pages.length, fontOk, issues: [...new Set(issues)].slice(0, 40) };
});
console.log(`쪽 수: ${report.pages}, 한글 폰트 로드: ${report.fontOk}`);
if (report.issues.length) console.log("레이아웃 경고:\n  " + report.issues.join("\n  "));
else console.log("레이아웃 경고 없음");

await page.pdf({ path: pdfPath, preferCSSPageSize: true, printBackground: true });
await browser.close();
console.log(`PDF 저장: ${pdfPath}`);
