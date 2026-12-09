const { chromium } = require('playwright');
const fs = require('fs');
const S = process.env.PF_SMOKE_DIR || __dirname;  // 토큰·시험 사진·스크린샷 위치
const tok = JSON.parse(fs.readFileSync(S + '/tokens.json', 'utf8'));
const B = process.env.PF_SMOKE_BASE || 'http://localhost:4173';
const results = [];
const ok = (n, c, e = '') => { results.push([n, !!c]); console.log((c ? '  OK  ' : '  FAIL') + '  ' + n + (c ? '' : '  ' + e)); };
(async () => {
  // 시험 사진 3장(없으면 만든다)
  const { execFileSync } = require('child_process');
  ['#c0392b', '#2980b9', '#27ae60'].forEach((c, i) => {
    const out = `${S}/p${i}.jpg`;
    if (!fs.existsSync(out)) execFileSync('python3', ['-c',
      'import sys;from PIL import Image,ImageDraw;im=Image.new("RGB",(1600,1100),sys.argv[1]);'
      + 'ImageDraw.Draw(im).rectangle((200,200,900,700),fill="white");im.save(sys.argv[2])', c, out]);
  });
  const browser = await chromium.launch();
  const errors = [];
  async function newPage(token, opts = {}) {
    const ctx = await browser.newContext(opts);
    if (token) await ctx.addInitScript((t) => localStorage.setItem('udj_journal_token', t), token);
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push('pageerror ' + e.message));
    p.on('console', (m) => { if (m.type() === 'error' && !/40[134]|Failed to load resource/.test(m.text())) errors.push(m.text()); });
    return p;
  }
  try {
    const p = await newPage(tok.student, { viewport: { width: 1280, height: 900 } });
    await p.goto(B + '/pf');
    await p.getByRole('heading').first().waitFor();
    ok('대시보드 열림', await p.locator('.pfh-tabs').count() === 1);
    ok('상단 메뉴에 포트폴리오', await p.locator('header nav a[href="/pf"]').count() === 1);
    await p.screenshot({ path: S + '/01_dashboard.png' });

    await p.goto(B + '/pf/new');
    await p.getByPlaceholder('예) 아두이노 스마트 화분 만들기').fill('스마트 화분 프로젝트');
    await p.getByPlaceholder('무엇을 한 활동인지 짧게').fill('토양 수분 센서로 자동 급수 화분을 만들었다.');
    // 사진 3장 한 번에 (제목만으로 활동이 자동 생성되어야 한다)
    await p.locator('input[type=file][multiple][accept^="image"]').setInputFiles([S + '/p0.jpg', S + '/p1.jpg', S + '/p2.jpg']);
    await p.waitForURL(/\/pf\/\d+\/edit/, { timeout: 15000 });
    await p.locator('.pfh-media-list li').nth(2).waitFor({ timeout: 20000 });
    ok('사진 3장 업로드 후 목록에 표시', await p.locator('.pfh-media-list li').count() === 3);
    ok('첫 사진이 대표 이미지', await p.locator('.pfh-media-list li.is-cover').count() === 1);
    const id = Number(p.url().match(/\/pf\/(\d+)\/edit/)[1]);
    ok('제목만으로 활동 자동 생성', id > 0);
    // 이미지가 실제로 그려졌는지(blob 로딩)
    await p.waitForFunction(() => [...document.querySelectorAll('.pfh-media-list img')].filter((i) => i.complete && i.naturalWidth > 0).length === 3, null, { timeout: 15000 });
    ok('썸네일 실제 표시(인증 이미지)', true);
    // 사진 설명 입력 → blur 저장
    const cap = p.locator('.pfh-media-meta input').first();
    await cap.fill('완성된 화분 사진'); await cap.blur();
    // 내용 입력
    await p.getByRole('button', { name: /활동 내용/ }).click();
    await p.getByPlaceholder('무엇을, 왜 하게 되었나요?').fill('식물이 자주 말라서 자동으로 물을 주는 화분을 만들었다.');
    await p.getByPlaceholder('내가 직접 맡은 일').fill('회로 설계와 코드 작성');
    await p.waitForTimeout(3500);
    ok('자동저장 표시', /자동저장/.test(await p.locator('.pfh-savebar .meta').innerText()));
    await p.screenshot({ path: S + '/02_edit.png', fullPage: true });
    await p.getByRole('button', { name: '완성' }).click();
    await p.waitForURL(new RegExp(`/pf/${id}$`));
    await p.locator('h1', { hasText: '스마트 화분 프로젝트' }).waitFor();
    ok('완성 저장 후 상세 화면', true);
    await p.locator('.pfh-gallery-item').nth(2).waitFor();
    ok('상세: 사진 갤러리 3장', await p.locator('.pfh-gallery-item').count() === 3);
    ok('상세: 사진 설명 저장됨', await p.locator('figcaption', { hasText: '완성된 화분 사진' }).count() === 1);
    ok('상세: 담당 역할 표시', await p.getByText('회로 설계와 코드 작성').count() === 1);
    await p.locator('.pfh-gallery-btn').first().click();
    await p.locator('.pfh-lightbox').waitFor();
    ok('확대 보기 열림 (1 / 3)', /1\s*\/\s*3/.test(await p.locator('.pfh-lightbox').innerText()));
    await p.keyboard.press('ArrowRight');
    ok('키보드로 다음 사진', /2\s*\/\s*3/.test(await p.locator('.pfh-lightbox').innerText()));
    await p.keyboard.press('Escape');
    ok('Esc 로 닫힘', await p.locator('.pfh-lightbox').count() === 0);
    await p.screenshot({ path: S + '/03_view.png', fullPage: true });
    // 점검
    await p.getByRole('button', { name: '점검' }).click();
    await p.getByText('점검 결과').waitFor();
    ok('점검 결과 표시', true);
    // 변경 이력
    await p.getByRole('button', { name: '변경 이력' }).click();
    await p.getByRole('heading', { name: '변경 이력' }).waitFor();
    ok('변경 이력 표시', await p.locator('.modal .pfh-journals li').count() >= 1);
    await p.getByRole('button', { name: '닫기' }).last().click();

    // 타임라인
    await p.goto(B + '/pf/timeline');
    await p.locator('.pfh-tl-item').first().waitFor();
    ok('타임라인 세로형 (활동 1개만 생성됨)', await p.locator('.pfh-tl-item').count() === 1);
    await p.getByRole('tab', { name: '카드형' }).click();
    ok('타임라인 카드형', await p.locator('.pfh-card').count() === 1);
    await p.screenshot({ path: S + '/04_timeline.png' });

    // 활동을 전체 공개로
    await p.goto(B + `/pf/${id}/edit`);
    await p.locator('select').nth(1).selectOption('public');
    await p.getByRole('button', { name: '임시저장' }).click();
    await p.getByText('저장했어요.').waitFor();
    ok('공개 범위 변경 저장', true);

    // 공개 페이지 설정
    await p.goto(B + '/pf/profile');
    await p.getByRole('radio', { name: '전체 공개' }).check();
    await p.getByPlaceholder('실명 대신 별명도 괜찮아요').fill('화분메이커');
    await p.getByRole('button', { name: '설정 저장' }).click();
    await p.getByText('저장했어요.').waitFor();
    const pubHref = await p.getByRole('link', { name: '내 공개 페이지 보기' }).getAttribute('href');
    ok('공개 페이지 주소 생성', /^\/p\/.+/.test(pubHref));
    // 공유 링크 + QR
    await p.getByRole('button', { name: '링크 만들기' }).click();
    await p.getByText('새 링크').waitFor();
    const shareUrl = await p.locator('.notice-ok input').inputValue();
    ok('공유 링크 생성(한 번만 표시)', /\/pf-share\//.test(shareUrl));
    await p.getByRole('button', { name: 'QR 코드' }).click();
    await p.locator('img[alt="공유 링크 QR 코드"]').waitFor();
    ok('QR 코드 표시', true);
    await p.screenshot({ path: S + '/05_profile.png', fullPage: true });

    // 로그아웃 상태로 공개 페이지
    const anon = await newPage(null, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await anon.goto(B + pubHref);
    await anon.locator('h1', { hasText: '화분메이커' }).waitFor();
    ok('비로그인 공개 페이지', true);
    await anon.waitForFunction(() => [...document.querySelectorAll('.pfh-card img')].some((i) => i.complete && i.naturalWidth > 0), null, { timeout: 10000 });
    ok('공개 페이지 사진 표시', true);
    ok('공개 페이지 robots noindex(검색 미허용)', (await anon.locator('meta[name=robots]').getAttribute('content')).includes('noindex'));
    ok('학교 이름 기본 숨김', (await anon.content()).indexOf('근명고') === -1);
    await anon.screenshot({ path: S + '/06_public_mobile.png', fullPage: true });
    const path = new URL(shareUrl).pathname;
    await anon.goto(B + path);
    await anon.locator('h1', { hasText: '화분메이커' }).waitFor();
    ok('공유 링크로 열람', true);
    // 활동 비공개 전환 후 공개 페이지에서 사라지는지
    await p.goto(B + `/pf/${id}/edit`);
    await p.locator('select').nth(1).selectOption('private');
    await p.getByRole('button', { name: '임시저장' }).click();
    await p.getByText('저장했어요.').waitFor();
    await anon.goto(B + pubHref);
    await anon.locator('h1', { hasText: '화분메이커' }).waitFor();
    ok('비공개 전환 → 공개 페이지에서 사라짐', (await anon.content()).indexOf('스마트 화분 프로젝트') === -1);

    // PDF
    await p.goto(B + '/pf/export');
    await p.getByRole('button', { name: '미리보기' }).click();
    await p.locator('iframe[title="PDF 미리보기"]').waitFor({ timeout: 30000 });
    const info = await p.locator('.panel', { hasText: '미리보기' }).innerText();
    ok('PDF 미리보기 생성 (' + info.match(/\d+쪽/)?.[0] + ')', /\d+쪽/.test(info));
    const [dl] = await Promise.all([p.waitForEvent('download'), p.getByRole('button', { name: 'PDF 저장' }).click()]);
    const fp = S + '/out.pdf'; await dl.saveAs(fp);
    ok('PDF 저장 파일명 ' + dl.suggestedFilename(), fs.readFileSync(fp).slice(0, 5).toString() === '%PDF-');

    // 모바일 작성 화면
    const m = await newPage(tok.student, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await m.goto(B + '/pf/new');
    await m.getByPlaceholder('예) 아두이노 스마트 화분 만들기').waitFor();
    const overflow = await m.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('모바일 작성 화면 가로 넘침 없음', !overflow);
    ok('모바일 카메라 입력(capture)', await m.locator('input[capture]').count() === 1);
    await m.screenshot({ path: S + '/07_edit_mobile.png', fullPage: true });

    // 관리자
    const ad = await newPage(tok.admin, { viewport: { width: 1280, height: 900 } });
    await ad.goto(B + '/admin');
    await ad.getByRole('button', { name: '포트폴리오' }).click();
    await ad.getByText('전체 포트폴리오').waitFor();
    ok('관리자 포트폴리오 현황', true);
    await ad.getByRole('button', { name: '포트폴리오' }).nth(1).click();
    await ad.locator('table td', { hasText: '스마트 화분' }).waitFor();
    ok('관리자 목록(이름 가림)', (await ad.content()).includes('홍*동'));
    await ad.screenshot({ path: S + '/08_admin.png', fullPage: true });
  } catch (e) {
    ok('예외 없이 진행', false, e.message.split('\n').slice(0,8).join(' / '));
  }
  ok('브라우저 콘솔 오류 없음', errors.length === 0, errors.slice(0, 5).join(' | '));
  const pass = results.filter((r) => r[1]).length;
  console.log(`\n${pass}/${results.length}`);
  await browser.close();
})();
