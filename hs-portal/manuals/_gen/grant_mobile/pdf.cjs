// grant_mobile.html → PDF(720×1280, 휴대폰 화면 비율) + 쪽 미리보기 PNG
const { chromium } = require("C:/Users/user/clwork/hs-portal/video/src/node_modules/playwright-core");
const path = require("path");
const out = process.argv[2];
(async () => {
  const b = await chromium.launch({ executablePath: "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 720, height: 1280 } });
  await p.goto("file:///" + path.join(__dirname, "grant_mobile.html").replace(/\\/g, "/"));
  await p.waitForTimeout(800);
  await p.pdf({ path: out, width: "720px", height: "1280px", printBackground: true, margin: { top: 0, bottom: 0, left: 0, right: 0 } });
  const n = await p.locator("section.page").count();
  for (let i = 0; i < n; i++) await p.locator("section.page").nth(i).screenshot({ path: path.join(__dirname, "preview", `p${String(i + 1).padStart(2, "0")}.png`) });
  console.log("pages", n);
  await b.close();
})();
