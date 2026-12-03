/* 우리동네 메일 - 화면 동작 */
const $ = (s) => document.querySelector(s);
const el = (tag, props = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') n.className = v;
    else if (k === 'style') n.style.cssText = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k === 'text') n.textContent = v;
    else n.setAttribute(k, v);
  }
  for (const c of kids) if (c != null) n.append(c);
  return n;
};

const S = {
  accounts: [], folders: {}, status: {}, view: { type: 'unified' },
  items: [], page: 0, total: 0, query: '', current: null, settings: {}, templates: [],
};

const FOLDER_NAMES = { '\\Inbox': '받은편지함', '\\Sent': '보낸편지함', '\\Drafts': '임시보관함', '\\Junk': '스팸함', '\\Trash': '휴지통' };
const folderLabel = (f) => FOLDER_NAMES[f.specialUse] || f.name;

function toast(msg, err = false, ms = 3500) {
  const t = $('#toast');
  t.textContent = msg; t.className = 'toast' + (err ? ' err' : '');
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add('hidden'), ms);
}

function fmtDate(ms, long = false) {
  if (!ms) return '';
  const d = new Date(ms); const now = new Date();
  const p = (n) => String(n).padStart(2, '0');
  if (long) return `${d.getFullYear()}.${p(d.getMonth() + 1)}.${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  if (d.toDateString() === now.toDateString()) return `${p(d.getHours())}:${p(d.getMinutes())}`;
  if (d.getFullYear() === now.getFullYear()) return `${d.getMonth() + 1}.${d.getDate()}`;
  return `${d.getFullYear()}.${d.getMonth() + 1}.${d.getDate()}`;
}
const fmtSize = (b) => (b > 1048576 ? (b / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round(b / 1024)) + 'KB');
const addrText = (list) => (list || []).map((a) => (a.name ? `${a.name} <${a.address}>` : a.address)).join(', ');
const accById = (id) => S.accounts.find((a) => a.id === id);

// ---------------------------------------------------------------- 왼쪽 메뉴
async function loadAccounts() {
  S.accounts = await mail.accounts();
  await Promise.all(S.accounts.map(async (a) => {
    try { S.folders[a.id] = await mail.folders(a.id); } catch (e) { S.folders[a.id] = []; S.status[a.id] = { online: false, error: e.message }; }
  }));
  renderNav();
}

function renderNav() {
  const nav = $('#nav');
  nav.replaceChildren();
  const totalUnseen = S.accounts.reduce((s, a) => s + ((S.folders[a.id] || []).find((f) => f.path === 'INBOX')?.unseen || 0), 0);
  nav.append(navItem('📥 모든 받은편지함', totalUnseen, S.view.type === 'unified', () => setView({ type: 'unified' })));
  if (!S.accounts.length) {
    nav.append(el('div', { class: 'small', style: 'padding:12px 4px;color:#94a3b8', text: '아래 "+ 계정 추가"로 메일 계정을 연결하세요.' }));
  }
  for (const a of S.accounts) {
    const st = S.status[a.id];
    nav.append(el('div', { class: 'nav-acc', title: st?.error || '' },
      el('span', { class: 'dot', style: `background:${a.color}` }),
      el('span', { text: a.email }),
      st && st.online === false ? el('span', { class: 'off', text: '연결 끊김' }) : null,
      el('span', { class: 'edit', text: '✎', title: '계정 설정', onclick: () => openAccountDlg(a) })));
    for (const f of S.folders[a.id] || []) {
      const active = S.view.type === 'folder' && S.view.accountId === a.id && S.view.folder === f.path;
      const it = navItem(folderLabel(f), f.unseen, active, () => setView({ type: 'folder', accountId: a.id, folder: f.path, label: `${folderLabel(f)} · ${a.email}` }));
      it.classList.add('nav-sub');
      nav.append(it);
    }
    const add = el('div', { class: 'nav-item nav-sub small', text: '+ 폴더 만들기', onclick: async () => {
      const name = prompt('새 폴더 이름');
      if (!name) return;
      try { await mail.createFolder(a.id, name.trim()); S.folders[a.id] = await mail.folders(a.id); renderNav(); toast('폴더를 만들었습니다.'); } catch (e) { toast(e.message, true); }
    } });
    add.style.opacity = '.6';
    nav.append(add);
  }
}

function navItem(label, count, active, onclick) {
  return el('div', { class: 'nav-item' + (active ? ' active' : ''), onclick }, el('span', { text: label }), count ? el('span', { class: 'count', text: String(count) }) : null);
}

function setView(v) {
  S.view = v; S.page = 0; S.query = ''; $('#search').value = '';
  renderNav();
  loadList();
}

// ---------------------------------------------------------------- 목록
async function loadList(append = false) {
  const title = S.view.type === 'unified' ? '모든 받은편지함' : S.view.label;
  $('#listTitle').textContent = title + (S.query ? ` — "${S.query}" 검색` : '');
  $('#listInfo').textContent = '불러오는 중…';
  if (!append) { $('#list').replaceChildren(); S.items = []; }
  try {
    let r;
    if (S.view.type === 'unified') {
      r = await mail.listUnified({ query: S.query });
      if (r.errors?.length) toast('일부 계정을 못 불러왔습니다: ' + r.errors.join(' / '), true, 6000);
    } else {
      r = await mail.list(S.view.accountId, S.view.folder, { page: S.page, pageSize: 50, query: S.query });
    }
    S.items = append ? S.items.concat(r.items) : r.items;
    S.total = r.total;
    renderList();
  } catch (e) {
    $('#listInfo').textContent = '';
    toast(e.message, true);
  }
}

function renderList() {
  const ul = $('#list');
  ul.replaceChildren();
  for (const m of S.items) {
    const a = accById(m.accountId);
    const li = el('li', { class: (m.seen ? '' : 'unread') + (isCurrent(m) ? ' sel' : ''), onclick: () => openMessage(m) },
      el('div', { class: 'from', text: (m.answered ? '↩ ' : '') + (m.folder === sentPath(m.accountId) ? '→ ' + m.to : m.from) }),
      el('div', { class: 'date', text: fmtDate(m.date) }),
      el('div', { class: 'subj', text: (m.hasAttachment ? '📎 ' : '') + m.subject }),
      S.view.type === 'unified' && a ? el('div', { class: 'acc' }, el('span', { class: 'acc-dot', style: `background:${a.color}` }), el('span', { text: a.email })) : null);
    li.dataset.key = keyOf(m);
    ul.append(li);
  }
  const shown = S.items.length;
  $('#listInfo').textContent = shown ? `${shown}통 표시${S.total > shown ? ` / 전체 ${S.total}통` : ''}` : (S.query ? '검색 결과가 없습니다.' : '메일이 없습니다.');
  $('#btnMore').classList.toggle('hidden', !(S.view.type === 'folder' && S.total > shown));
}

const keyOf = (m) => `${m.accountId}|${m.folder}|${m.uid}`;
const isCurrent = (m) => S.current && keyOf(S.current) === keyOf(m);
const sentPath = (id) => (S.folders[id] || []).find((f) => f.specialUse === '\\Sent')?.path;

// ---------------------------------------------------------------- 읽기
async function openMessage(m, opts = {}) {
  try {
    const msg = await mail.message(m.accountId, m.folder, m.uid, opts);
    S.current = msg;
    const it = S.items.find((x) => keyOf(x) === keyOf(m));
    if (it && !it.seen) { it.seen = true; adjustUnseen(m.accountId, m.folder, -1); }
    renderList();
    renderReader(msg, !!opts.showImages);
  } catch (e) { toast(e.message, true); }
}

function adjustUnseen(id, folder, d) {
  const f = (S.folders[id] || []).find((x) => x.path === folder);
  if (f) { f.unseen = Math.max(0, (f.unseen || 0) + d); renderNav(); }
}

function renderReader(msg, imagesShown) {
  $('#empty').classList.add('hidden');
  $('#reader').classList.remove('hidden');
  $('#rSubject').textContent = msg.subject;
  $('#rFrom').textContent = addrText(msg.from);
  $('#rDate').textContent = fmtDate(msg.date, true);
  $('#rTo').textContent = addrText(msg.to);
  $('#rCc').textContent = addrText(msg.cc);
  $('#rCcRow').classList.toggle('hidden', !msg.cc.length);
  const a = accById(msg.accountId);
  $('#rAccount').replaceChildren(el('span', { class: 'acc-dot', style: `background:${a?.color || '#999'}` }), document.createTextNode(` ${msg.email} 의 ${folderName(msg.accountId, msg.folder)}`));
  const auth = $('#rAuth'); auth.replaceChildren();
  for (const k of ['spf', 'dkim', 'dmarc']) {
    const v = msg.auth?.[k];
    if (v) auth.append(el('span', { class: 'badge ' + (v === 'pass' ? 'pass' : v === 'fail' ? 'fail' : ''), text: `${k.toUpperCase()} ${v}` }));
  }
  $('#rImages').classList.toggle('hidden', !(msg.blockedImages > 0 && !imagesShown));
  $('#rImgCount').textContent = msg.blockedImages;
  const atts = $('#rAtts'); atts.replaceChildren();
  for (const at of msg.attachments) {
    atts.append(el('span', { class: 'att', title: '눌러서 저장', onclick: async () => {
      try { const p = await mail.saveAttachment(msg.accountId, msg.folder, msg.uid, at.idx, at.filename); if (p) { toast('저장했습니다: ' + p); mail.showInFolder(p); } } catch (e) { toast(e.message, true); }
    } }, `📎 ${at.filename} (${fmtSize(at.size)})`));
  }
  const csp = `default-src 'none'; img-src data: ${imagesShown ? 'https: http:' : ''}; style-src 'unsafe-inline'; font-src data:;`;
  $('#rBody').srcdoc = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${csp}"><base target="_blank"><style>body{font-family:'Malgun Gothic',sans-serif;font-size:14px;line-height:1.6;color:#1f2430;margin:6px 2px;word-break:break-word;overflow-wrap:anywhere}img{max-width:100%;height:auto}blockquote{border-left:3px solid #ddd;margin:0;padding-left:10px;color:#555}table{max-width:100%}</style></head><body>${msg.html}</body></html>`;
  const mv = $('#moveTo');
  mv.replaceChildren(el('option', { value: '', text: '폴더로 이동…' }));
  for (const f of S.folders[msg.accountId] || []) if (f.path !== msg.folder) mv.append(el('option', { value: f.path, text: folderLabel(f) }));
}

function folderName(id, path) {
  const f = (S.folders[id] || []).find((x) => x.path === path);
  return f ? folderLabel(f) : path;
}

function clearReader() {
  S.current = null;
  $('#reader').classList.add('hidden');
  $('#empty').classList.remove('hidden');
}

async function act(kind) {
  const m = S.current;
  if (!m) return;
  try {
    if (kind === 'reply' || kind === 'replyAll' || kind === 'forward') return openCompose(kind, m);
    if (kind === 'unread') { await mail.setSeen(m.accountId, m.folder, m.uid, false); const it = S.items.find((x) => keyOf(x) === keyOf(m)); if (it) it.seen = false; adjustUnseen(m.accountId, m.folder, 1); renderList(); toast('안 읽음으로 표시했습니다.'); return; }
    if (kind === 'junk') { await mail.junk(m.accountId, m.folder, m.uid); toast('스팸함으로 옮겼습니다.'); }
    if (kind === 'delete') { const r = await mail.remove(m.accountId, m.folder, m.uid); toast(r === 'deleted' ? '완전히 지웠습니다.' : '휴지통으로 옮겼습니다.'); }
    S.items = S.items.filter((x) => keyOf(x) !== keyOf(m));
    clearReader(); renderList();
    S.folders[m.accountId] = await mail.folders(m.accountId); renderNav();
  } catch (e) { toast(e.message, true); }
}

// ---------------------------------------------------------------- 쓰기
let draftCtx = {};
let draftFiles = [];

function quoteOf(msg) {
  const who = addrText(msg.from);
  const body = (msg.text || '').trim().split('\n').map((l) => '> ' + l).join('\n');
  return `${fmtDate(msg.date, true)}, ${who} 님이 쓴 글:\n${body}`;
}

function forwardHead(msg) {
  return ['---------- 전달된 메일 ----------', `보낸 사람: ${addrText(msg.from)}`, `날짜: ${fmtDate(msg.date, true)}`, `제목: ${msg.subject}`, `받는 사람: ${addrText(msg.to)}`, msg.cc.length ? `참조: ${addrText(msg.cc)}` : null, '', (msg.text || '').trim()].filter((x) => x != null).join('\n');
}

function openCompose(kind = 'new', msg = null) {
  if (!S.accounts.length) { toast('먼저 계정을 추가하세요.', true); return; }
  const sel = $('#cFrom');
  sel.replaceChildren(...S.accounts.map((a) => el('option', { value: a.id, text: a.name ? `${a.name} <${a.email}>` : a.email })));
  const defAcc = msg ? msg.accountId : (S.view.type === 'folder' ? S.view.accountId : S.accounts[0].id);
  sel.value = defAcc;
  draftCtx = { kind }; draftFiles = [];
  let to = '', cc = '', subject = '', quote = '';
  if (msg) {
    const me = accById(msg.accountId)?.email;
    const pre = (p, s) => (new RegExp('^' + p + ':', 'i').test(s) ? s : `${p}: ${s}`);
    if (kind === 'reply' || kind === 'replyAll') {
      const target = msg.replyTo.length ? msg.replyTo : msg.from;
      to = addrText(target);
      if (kind === 'replyAll') {
        const others = [...msg.to, ...msg.cc].filter((x) => x.address && x.address.toLowerCase() !== me && !target.some((t) => t.address === x.address));
        cc = addrText(others);
      }
      subject = pre('Re', msg.subject);
      quote = quoteOf(msg);
      draftCtx.inReplyTo = msg.messageId;
      draftCtx.references = [...(msg.references || []), msg.messageId].filter(Boolean);
      draftCtx.replyTo = { folder: msg.folder, uid: msg.uid };
    } else if (kind === 'forward') {
      subject = pre('Fwd', msg.subject);
      quote = forwardHead(msg);
      draftCtx.forward = { folder: msg.folder, uid: msg.uid };
      if (msg.attachments.length) draftCtx.fwdNote = `원본 첨부 ${msg.attachments.length}개가 함께 전달됩니다: ` + msg.attachments.map((a) => a.filename).join(', ');
    }
  }
  $('#cTitle').textContent = { new: '새 메일', reply: '답장', replyAll: '전체 답장', forward: '전달' }[kind];
  $('#cTo').value = to; $('#cCc').value = cc; $('#cBcc').value = ''; $('#cSubject').value = subject;
  $('#cBody').value = '';
  $('#cQuote').textContent = quote;
  $('#cQuoteBox').classList.toggle('hidden', !quote);
  $('#cQuoteBox').open = kind === 'forward';
  draftCtx.quote = quote;
  renderFiles(); updateSig();
  $('#cStatus').textContent = '';
  $('#cTemplate').replaceChildren(el('option', { value: '', text: '자주 쓰는 답장 넣기…' }), ...S.templates.map((t) => el('option', { value: t.id, text: t.title })));
  show('#compose');
  (to ? $('#cBody') : $('#cTo')).focus();
}

function renderFiles() {
  const parts = draftFiles.map((f, i) => el('span', { class: 'att', title: '눌러서 빼기', onclick: () => { draftFiles.splice(i, 1); renderFiles(); } }, `📎 ${f.name} (${fmtSize(f.size)}) ✕`));
  $('#cFiles').replaceChildren(...parts, draftCtx.fwdNote ? el('span', { class: 'muted', text: ' ' + draftCtx.fwdNote }) : '');
}

function updateSig() {
  const a = accById($('#cFrom').value);
  $('#cSig').textContent = a?.signature ? `서명이 자동으로 붙습니다: ${a.signature.split('\n')[0]}…` : '';
}

async function doSend() {
  const id = $('#cFrom').value;
  const to = $('#cTo').value.trim();
  if (!to) { $('#cStatus').textContent = '받는 사람을 입력하세요.'; $('#cStatus').className = 'small err'; return; }
  const total = draftFiles.reduce((s, f) => s + f.size, 0);
  if (total > 24 * 1048576) { $('#cStatus').textContent = '첨부 합계가 24MB 를 넘습니다(서버 한도 25MB).'; $('#cStatus').className = 'small err'; return; }
  if (!$('#cSubject').value.trim() && !confirm('제목 없이 보낼까요?')) return;
  $('#btnSend').disabled = true;
  $('#cStatus').textContent = '보내는 중…'; $('#cStatus').className = 'small';
  try {
    const r = await mail.send(id, {
      to, cc: $('#cCc').value.trim(), bcc: $('#cBcc').value.trim(), subject: $('#cSubject').value.trim(),
      body: $('#cBody').value, quote: draftCtx.quote, files: draftFiles.map((f) => f.path),
      inReplyTo: draftCtx.inReplyTo, references: draftCtx.references, replyTo: draftCtx.replyTo, forward: draftCtx.forward,
    });
    hide('#compose');
    toast(r.savedToSent ? '보냈습니다.' : '보냈습니다(보낸편지함 저장은 실패).');
    S.folders[id] = await mail.folders(id); renderNav();
    if (S.view.type === 'folder' && S.view.folder === sentPath(id)) loadList();
  } catch (e) {
    $('#cStatus').textContent = e.message; $('#cStatus').className = 'small err';
  } finally { $('#btnSend').disabled = false; }
}

// ---------------------------------------------------------------- 계정 창
let editingAcc = null;
function openAccountDlg(a = null) {
  editingAcc = a;
  $('#aTitle').textContent = a ? '계정 설정' : '계정 추가';
  $('#aEmail').value = a?.email || ''; $('#aEmail').disabled = !!a;
  $('#aPass').value = '';
  $('#aPassHint').textContent = a ? '바꿀 때만 입력' : '';
  $('#aName').value = a?.name || ''; $('#aSig').value = a?.signature || '';
  $('#aImapHost').value = a?.imapHost || ''; $('#aImapPort').value = a?.imapPort || 993;
  $('#aSmtpHost').value = a?.smtpHost || ''; $('#aSmtpPort').value = a?.smtpPort || 587;
  $('#btnRemoveAccount').classList.toggle('hidden', !a);
  $('#aStatus').textContent = '';
  show('#accountDlg');
  (a ? $('#aName') : $('#aEmail')).focus();
}

async function saveAccount() {
  const email = $('#aEmail').value.trim();
  const input = {
    id: editingAcc?.id, email, password: $('#aPass').value, name: $('#aName').value, signature: $('#aSig').value,
    imapHost: $('#aImapHost').value.trim() || email.split('@')[1], imapPort: Number($('#aImapPort').value || 993),
    smtpHost: $('#aSmtpHost').value.trim() || $('#aImapHost').value.trim() || email.split('@')[1], smtpPort: Number($('#aSmtpPort').value || 587),
  };
  if (!editingAcc && !input.password) { $('#aStatus').textContent = '비밀번호를 입력하세요.'; $('#aStatus').className = 'small err'; return; }
  $('#btnSaveAccount').disabled = true;
  $('#aStatus').textContent = input.password ? '서버에 연결해 보는 중…' : '저장 중…'; $('#aStatus').className = 'small';
  try {
    await mail.saveAccount(input);
    $('#aPass').value = '';
    hide('#accountDlg');
    toast('계정을 저장했습니다.');
    await loadAccounts();
    if (S.view.type === 'unified') loadList();
  } catch (e) {
    $('#aStatus').textContent = e.message; $('#aStatus').className = 'small err';
  } finally { $('#btnSaveAccount').disabled = false; }
}

async function removeAccount() {
  if (!editingAcc || !confirm(`${editingAcc.email} 계정을 이 프로그램에서 뺄까요?\n(서버의 메일은 지워지지 않습니다)`)) return;
  await mail.removeAccount(editingAcc.id);
  hide('#accountDlg');
  delete S.folders[editingAcc.id];
  await loadAccounts(); setView({ type: 'unified' });
}

// ---------------------------------------------------------------- 설정 창
async function openSettings() {
  S.settings = await mail.settings();
  S.templates = await mail.templates();
  $('#sAutostart').checked = !!S.settings.autostart;
  $('#sNotify').checked = !!S.settings.notify;
  $('#sClose').checked = !!S.settings.closeToTray;
  $('#sImages').checked = !!S.settings.showImages;
  renderTpls();
  const info = await mail.info();
  $('#appInfo').textContent = `우리동네 메일 ${info.version} · 비밀번호는 이 PC 의 Windows 보안 저장소로 암호화해 보관합니다.`;
  $('#sStatus').textContent = '';
  show('#settingsDlg');
}

function renderTpls() {
  $('#tplList').replaceChildren(...S.templates.map((t, i) => el('div', { class: 'tpl' },
    el('div', { class: 'row' },
      el('input', { value: t.title, oninput: (e) => { t.title = e.target.value; } }),
      el('button', { class: 'danger', text: '삭제', onclick: () => { S.templates.splice(i, 1); renderTpls(); } })),
    (() => { const ta = el('textarea', { oninput: (e) => { t.body = e.target.value; } }); ta.value = t.body; return ta; })())));
}

async function saveSettings() {
  try {
    S.settings = await mail.setSettings({ autostart: $('#sAutostart').checked, notify: $('#sNotify').checked, closeToTray: $('#sClose').checked, showImages: $('#sImages').checked });
    S.templates = await mail.setTemplates(S.templates);
    hide('#settingsDlg'); toast('설정을 저장했습니다.');
  } catch (e) { $('#sStatus').textContent = e.message; $('#sStatus').className = 'small err'; }
}

// ---------------------------------------------------------------- 공통
function show(s) { $(s).classList.remove('hidden'); }
function hide(s) { $(s).classList.add('hidden'); }

document.querySelectorAll('[data-close]').forEach((b) => b.addEventListener('click', () => b.closest('.modal').classList.add('hidden')));
document.querySelectorAll('.read-tools [data-act]').forEach((b) => b.addEventListener('click', () => act(b.dataset.act)));
$('#btnCompose').onclick = () => openCompose('new');
$('#btnAddAccount').onclick = () => openAccountDlg(null);
$('#btnSettings').onclick = openSettings;
$('#btnSaveAccount').onclick = saveAccount;
$('#btnRemoveAccount').onclick = removeAccount;
$('#btnSaveSettings').onclick = saveSettings;
$('#btnAddTpl').onclick = () => { S.templates.push({ title: '새 답장 문구', body: '' }); renderTpls(); };
$('#btnSend').onclick = doSend;
$('#cFrom').onchange = updateSig;
$('#btnAttach').onclick = async () => { const f = await mail.pickFiles(); draftFiles.push(...f); renderFiles(); };
$('#cTemplate').onchange = (e) => {
  const t = S.templates.find((x) => x.id === e.target.value);
  if (t) { const ta = $('#cBody'); ta.value = (ta.value ? ta.value + '\n' : '') + t.body; ta.focus(); }
  e.target.value = '';
};
$('#btnRefresh').onclick = async () => { await loadAccounts(); loadList(); };
$('#btnMore').onclick = () => { S.page++; loadList(true); };
$('#search').addEventListener('keydown', (e) => { if (e.key === 'Enter') { S.query = e.target.value.trim(); S.page = 0; loadList(); } });
$('#btnShowImages').onclick = () => S.current && openMessage(S.current, { showImages: true });
$('#moveTo').onchange = async (e) => {
  const m = S.current; const target = e.target.value;
  if (!m || !target) return;
  try { await mail.move(m.accountId, m.folder, m.uid, target); toast(`${folderName(m.accountId, target)}(으)로 옮겼습니다.`); S.items = S.items.filter((x) => keyOf(x) !== keyOf(m)); clearReader(); renderList(); S.folders[m.accountId] = await mail.folders(m.accountId); renderNav(); }
  catch (er) { toast(er.message, true); }
};
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') document.querySelectorAll('.modal:not(.hidden)').forEach((m) => m.classList.add('hidden'));
  if (e.ctrlKey && e.key === 'Enter' && !$('#compose').classList.contains('hidden')) doSend();
});

mail.on('mail:new', async (p) => {
  const f = (S.folders[p.accountId] || []).find((x) => x.path === 'INBOX');
  if (f) { f.unseen = (f.unseen || 0) + 1; renderNav(); }
  if (S.view.type === 'unified' || (S.view.accountId === p.accountId && S.view.folder === 'INBOX')) loadList();
});
mail.on('mail:open', (p) => openMessage(p));
mail.on('account:status', (p) => { S.status[p.accountId] = p; renderNav(); });
mail.on('ui:compose', () => openCompose('new'));

(async () => {
  S.settings = await mail.settings();
  S.templates = await mail.templates();
  await loadAccounts();
  loadList();
  if (!S.accounts.length) openAccountDlg(null);
  setInterval(async () => { try { await loadAccounts(); } catch {} }, 5 * 60 * 1000);
})();

window.__ui = { openMessage, openCompose, setView, S, loadList, loadAccounts };
