// 개발용 자체 시험: 실제 메일 서버에 시험 계정 2개로 붙어 주고받기·알림·첨부·답장·전달·폴더 동작을 확인
// 실행: MAILAPP_E1/P1, MAILAPP_E2/P2 환경변수(비밀번호는 출력하지 않음), MAILAPP_SHOTS(스크린샷 폴더)
const fs = require('fs');
const os = require('os');
const path = require('path');
const nodemailer = require('nodemailer');
const { testAccount } = require('./mail');

module.exports = async function selftest({ win, store, connFor, events }) {
  const env = process.env;
  const shots = env.MAILAPP_SHOTS || os.tmpdir();
  const results = [];
  const logFile = path.join(shots, 'selftest.log');
  fs.writeFileSync(logFile, '');
  console.log = ((orig) => (...a) => { try { fs.appendFileSync(logFile, a.join(' ') + '\n'); } catch {} orig(...a); })(console.log);
  const log = (s) => console.log(s);
  log('[selftest] 시작 ' + new Date().toISOString());
  const ok = (name, cond, extra = '') => { results.push([name, !!cond]); log(`[selftest] ${cond ? 'PASS' : 'FAIL'} ${name} ${extra}`); };
  const guard = (p, ms, what) => Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error('시간 초과: ' + what)), ms))]);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const waitEvent = (type, pred, ms) => new Promise((res, rej) => {
    const t = setTimeout(() => { events.off(type, h); rej(new Error('timeout ' + type)); }, ms);
    const h = (p) => { if (pred(p)) { clearTimeout(t); events.off(type, h); res(p); } };
    events.on(type, h);
  });
  const shot = async (name) => {
    await sleep(800);
    const img = await win.webContents.capturePage();
    const f = path.join(shots, name + '.png');
    fs.writeFileSync(f, img.toPNG());
    console.log('[selftest] shot', f);
  };

  const A = { email: env.MAILAPP_E1, password: env.MAILAPP_P1, name: '기록해 시험', signature: '우리동네소프트 기록해 팀' };
  const B = { email: env.MAILAPP_E2, password: env.MAILAPP_P2, name: '준비해 시험', signature: '' };

  // 1. 연결 시험 + 틀린 비밀번호
  await guard(testAccount(A), 40000, 'A 연결'); ok('A 연결 시험(IMAP+SMTP)', true);
  await guard(testAccount(B), 40000, 'B 연결'); ok('B 연결 시험(IMAP+SMTP)', true);
  // 틀린 비밀번호 시험은 서버 Fail2ban(10분 5회)에 걸리지 않게 따로 켤 때만
  if (env.MAILAPP_TEST_WRONGPW === '1') {
    let wrong = '';
    try { await guard(testAccount({ ...A, password: 'wrong-password-123' }), 40000, '틀린 비번'); } catch (e) { wrong = e.message; }
    ok('틀린 비밀번호 안내', /비밀번호가 맞지 않/.test(wrong), wrong);
  }

  const a = await store.upsertAccount(A);
  const b = await store.upsertAccount(B);
  const raw = JSON.parse(fs.readFileSync(path.join(require('electron').app.getPath('userData'), 'config.json'), 'utf-8'));
  ok('비밀번호 평문 저장 안 함', !JSON.stringify(raw).includes(A.password) && !JSON.stringify(raw).includes(B.password));

  const ca = connFor(a.id), cb = connFor(b.id);
  await waitEvent('status', (p) => p.accountId === b.id && p.online, 20000);
  ok('B 새 메일 감시(IDLE) 연결', true);

  const fa = await ca.folders();
  ok('폴더 목록(받은·보낸·임시·스팸·휴지통)', ['\\Inbox', '\\Sent', '\\Drafts', '\\Junk', '\\Trash'].every((u) => fa.some((f) => f.specialUse === u)), fa.map((f) => f.path).join(','));

  // 2. A → B 첨부 발송, B 에 새 메일 알림
  const tag = 'T' + Date.now().toString(36);
  const tmp = path.join(os.tmpdir(), `시험첨부-${tag}.txt`);
  const content = Buffer.from('PC 프로그램 첨부 시험 ' + 'ABCDEFGHIJ'.repeat(30000));
  fs.writeFileSync(tmp, content);
  const gotNew = waitEvent('newmail', (p) => p.accountId === b.id && p.subject.includes(tag), 45000);
  const s1 = await ca.send({ to: B.email, subject: `PC앱 발송 시험 ${tag}`, body: '안녕하세요.\nPC 프로그램에서 보낸 시험 메일입니다.', files: [tmp] });
  ok('A→B 보내기', s1.ok);
  ok('A 보낸편지함 저장', s1.savedToSent);
  const ev = await gotNew;
  ok('B 새 메일 알림 이벤트', !!ev, ev.subject);

  // 3. B 에서 읽기 + 첨부 저장
  const msg = await cb.get('INBOX', ev.uid);
  ok('읽기: 제목·보낸이', msg.subject.includes(tag) && msg.from[0].address === A.email && msg.from[0].name === A.name);
  ok('읽기: 서명 포함', msg.text.includes('우리동네소프트 기록해 팀'));
  ok('읽기: 첨부 1개', msg.attachments.length === 1, msg.attachments.map((x) => x.filename).join());
  const saved = path.join(os.tmpdir(), `saved-${tag}.txt`);
  await cb.saveAttachment('INBOX', ev.uid, msg.attachments[0].idx, saved);
  ok('첨부 저장 내용 동일', Buffer.compare(fs.readFileSync(saved), content) === 0, `${fs.statSync(saved).size} bytes`);
  ok('DKIM 서명(보낸 도메인)', msg.dkimDomain === A.email.split('@')[1], msg.dkimDomain);

  // 4. 답장·전달 (B → A)
  await cb.send({ to: A.email, subject: `Re: ${msg.subject}`, body: '답장 시험입니다.', quote: '> 원문', inReplyTo: msg.messageId, references: [msg.messageId], replyTo: { folder: 'INBOX', uid: ev.uid } });
  await cb.send({ to: A.email, subject: `Fwd: ${msg.subject}`, body: '전달 시험입니다.', quote: '---- 전달된 메일 ----', forward: { folder: 'INBOX', uid: ev.uid } });
  let la, re, fw;
  for (let i = 0; i < 15; i++) {
    await sleep(2000);
    la = await ca.list('INBOX', { query: tag });
    re = la.items.find((x) => /^Re:/.test(x.subject));
    fw = la.items.find((x) => /^Fwd:/.test(x.subject));
    if (re && fw) break;
  }
  ok('A 가 답장 받음', !!re);
  log('[selftest] A INBOX 검색: ' + la.items.map((x) => `${x.uid}:${x.subject.slice(0, 12)}:att=${x.hasAttachment}`).join(' | '));
  ok('A 가 전달 받음(첨부 포함)', !!fw && fw.hasAttachment);
  if (re) { const rm = await ca.get('INBOX', re.uid); ok('답장 스레드 머리글(References)', rm.references.includes(msg.messageId), rm.references.join(' ')); }
  const lbI = await cb.list('INBOX', { query: tag });
  const orig = lbI.items.find((x) => x.uid === ev.uid);
  ok('원본에 답장 표시(\\Answered)', orig && orig.answered);
  const lbS = await cb.list(cb.folderOf('\\Sent', 'Sent'), { query: tag });
  ok('B 보낸편지함에 2통', lbS.items.length >= 2, String(lbS.items.length));

  // 5. 안 읽음·스팸·이동·삭제
  await cb.setSeen('INBOX', ev.uid, false);
  ok('안 읽음 표시', !(await cb.list('INBOX', { query: tag })).items.find((x) => x.uid === ev.uid).seen);
  await cb.junk('INBOX', ev.uid);
  const inJunk = await cb.list(cb.folderOf('\\Junk', 'Junk'), { query: tag });
  ok('스팸함으로 이동', inJunk.items.length >= 1);
  const r = await cb.remove(cb.folderOf('\\Junk', 'Junk'), inJunk.items[0].uid);
  const inTrash = await cb.list(cb.folderOf('\\Trash', 'Trash'), { query: tag });
  ok('삭제 → 휴지통', r === 'trash' && inTrash.items.length >= 1);

  // 6. 위험한 HTML 메일 정리
  const t = nodemailer.createTransport({ host: a.smtpHost, port: 587, secure: false, requireTLS: true, auth: { user: A.email, pass: A.password } });
  const evil = waitEvent('newmail', (p) => p.accountId === b.id && p.subject.includes('HTML') && p.subject.includes(tag), 45000);
  await t.sendMail({ from: A.email, to: B.email, subject: `HTML 보안 시험 ${tag}`, html: `<p onclick="alert(1)">본문 <b>굵게</b></p><script>alert(2)</script><img src="https://example.com/track.png"><a href="javascript:alert(3)">x</a><a href="https://udjschool.ggm.kr">링크</a><form action="https://x"><input name=a></form><iframe src="https://x"></iframe>` });
  const ev2 = await evil;
  const hm = await cb.get('INBOX', ev2.uid);
  ok('HTML: script·onclick·form·iframe·javascript: 제거', !/<script|onclick|<form|<iframe|javascript:/i.test(hm.html), hm.html.slice(0, 160));
  ok('HTML: 바깥 이미지 차단', hm.blockedImages === 1 && !/[\s<]src="https:\/\/example/.test(hm.html), 'blocked=' + hm.blockedImages);
  ok('HTML: 링크는 새 창(target=_blank)', /href="https:\/\/udjschool\.ggm\.kr"[^>]*target="_blank"/.test(hm.html));

  // 7. 화면 스크린샷
  win.webContents.on('console-message', (e) => log(`[renderer ${e.level}] ${e.message} (${e.sourceId}:${e.lineNumber})`));
  win.setSize(1280, 820); win.center(); win.show();
  await win.webContents.executeJavaScript(`(async () => { document.querySelectorAll('.modal').forEach(m => m.classList.add('hidden')); await window.__ui.loadAccounts(); window.__ui.setView({ type: 'unified' }); })()`);
  await sleep(3500);
  await shot('1-unified');
  await win.webContents.executeJavaScript(`(async () => { const it = window.__ui.S.items.find(x => x.subject.includes('HTML')) || window.__ui.S.items[0]; if (it) await window.__ui.openMessage(it); })()`);
  await shot('2-read');
  log('[selftest] 본문 iframe: ' + await win.webContents.executeJavaScript(`(() => { const f = document.getElementById('rBody'); const r = f.getBoundingClientRect(); return JSON.stringify({ srcdocLen: f.srcdoc.length, w: r.width, h: r.height, top: r.top, cur: !!window.__ui.S.current }); })()`));
  await win.webContents.executeJavaScript(`(async () => { const it = window.__ui.S.items.find(x => /^Fwd:/.test(x.subject) || x.hasAttachment); if (it) { await window.__ui.openMessage(it); } })()`);
  await shot('3-read-attachment');
  await win.webContents.executeJavaScript(`window.__ui.openCompose('reply', window.__ui.S.current)`);
  await shot('4-reply');

  const failed = results.filter((x) => !x[1]);
  console.log(`[selftest] 결과: ${results.length - failed.length}/${results.length} 통과`);
  for (const id of [a.id, b.id]) try { await connFor(id).close(); } catch {}
  return failed.length === 0;
};
