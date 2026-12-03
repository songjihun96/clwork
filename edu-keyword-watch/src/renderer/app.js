/* global api */
const $ = (sel) => document.querySelector(sel);
const LAYOUTS = { 1: [1, 1], 2: [2, 1], 3: [3, 1], 4: [2, 2], 6: [3, 2], 9: [3, 3] };
const MAX_PANES = 9;

const state = {
  settings: { keywords: [], disabled: [], delayMs: 400 },
  sources: [],
  data: { items: {}, lastRun: null, lastErrors: [] },
  checked: new Set(),
  layout: Number(localStorage.getItem('layout')) || 4,
  zoom: Number(localStorage.getItem('zoom')) || 0.8,
  focus: 0,
  panes: [], // { el, webview, item }
  crawling: false,
  making: false,
};

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const itemsArray = () => Object.values(state.data.items);
const isNew = (it) => state.data.lastRun && it.firstSeen === state.data.lastRun.at && state.data.lastRun.added < itemsArray().length;

// ---------- 키워드 ----------
function renderKeywords() {
  const box = $('#kwBox');
  box.innerHTML = state.settings.keywords.map((k) => `<span class="kw" data-k="${esc(k)}" title="눌러서 빼기">${esc(k)}</span>`).join('')
    + '<input id="kwInput" placeholder="키워드 추가 후 Enter">';
  box.querySelectorAll('.kw').forEach((el) => el.addEventListener('click', async () => {
    if (state.settings.keywords.length <= 1) return;
    state.settings = await api.saveSettings({ keywords: state.settings.keywords.filter((k) => k !== el.dataset.k) });
    renderKeywords();
  }));
  $('#kwInput').addEventListener('keydown', async (e) => {
    if (e.key !== 'Enter') return;
    const v = e.target.value.trim();
    if (!v || state.settings.keywords.includes(v)) { e.target.value = ''; return; }
    state.settings = await api.saveSettings({ keywords: [...state.settings.keywords, v] });
    renderKeywords();
    $('#kwInput').focus();
  });
}

// ---------- 목록 ----------
function fillSelect(sel, values, label) {
  const cur = sel.value;
  sel.innerHTML = `<option value="">${label}</option>` + values.map((v) => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
  if (values.includes(cur)) sel.value = cur;
}

// 기관 선택: 시도별 묶음(optgroup). "시도:서울"을 고르면 그 시도 본청·지원청 전부.
function refreshAgencyOptions() {
  const group = $('#fGroup').value;
  const items = itemsArray().filter((i) => !group || i.group === group);
  const order = Array.from(new Set(state.sources.map((s) => s.agency)));
  const bySido = new Map();
  for (const a of Array.from(new Set(items.map((i) => i.agency))).sort((x, y) => order.indexOf(x) - order.indexOf(y))) {
    const sido = items.find((i) => i.agency === a).sido || a;
    if (!bySido.has(sido)) bySido.set(sido, []);
    bySido.get(sido).push(a);
  }
  const sel = $('#fAgency');
  const cur = sel.value;
  sel.innerHTML = '<option value="">전체 기관</option>' + Array.from(bySido.entries()).map(([sido, list]) => (list.length > 1
    ? `<optgroup label="${esc(sido)}"><option value="시도:${esc(sido)}">${esc(sido)} 전체</option>${list.map((a) => `<option value="${esc(a)}">${esc(a)}</option>`).join('')}</optgroup>`
    : `<option value="${esc(list[0])}">${esc(list[0])}</option>`)).join('');
  if ([...sel.options].some((o) => o.value === cur)) sel.value = cur;
}

function refreshFilterOptions() {
  const items = itemsArray();
  refreshAgencyOptions();
  fillSelect($('#fBoard'), Array.from(new Set(items.map((i) => i.board))).sort(), '전체 게시판');
  fillSelect($('#fKeyword'), Array.from(new Set(items.flatMap((i) => i.keywords || []))), '전체 키워드');
}

const whereOf = (it) => it.where || ['제목'];

function filteredItems() {
  const text = $('#fText').value.trim().toLowerCase();
  const group = $('#fGroup').value;
  const agency = $('#fAgency').value;
  const where = $('#fWhere').value;
  const board = $('#fBoard').value;
  const kw = $('#fKeyword').value;
  const days = Number($('#fPeriod').value) || 0;
  const onlyNew = $('#fNew').checked;
  const onlyUnread = $('#fUnread').checked;
  const since = days ? new Date(Date.now() - days * 86400000).toISOString().slice(0, 10) : '';
  return itemsArray()
    .filter((it) => (!text || it.title.toLowerCase().includes(text))
      && (!group || it.group === group)
      && (!agency || (agency.startsWith('시도:') ? (it.sido || it.agency) === agency.slice(3) : it.agency === agency))
      && (!where || whereOf(it).some((w) => w.startsWith(where)))
      && (!board || it.board === board)
      && (!kw || (it.keywords || []).includes(kw))
      && (!since || (it.date || it.firstSeen.slice(0, 10)) >= since)
      && (!onlyNew || isNew(it))
      && (!onlyUnread || !it.read))
    .sort((a, b) => (b.date || '').localeCompare(a.date || '') || b.firstSeen.localeCompare(a.firstSeen));
}

function renderList() {
  const list = filteredItems();
  const ul = $('#items');
  const total = itemsArray().length;
  $('#count').textContent = total ? `${list.length}건 / 전체 ${total}건` : '';
  if (!total) {
    ul.innerHTML = '<li class="empty">아직 모은 글이 없습니다.<br>위의 <b>수집 시작</b>을 눌러 주세요.</li>';
  } else if (!list.length) {
    ul.innerHTML = '<li class="empty">조건에 맞는 글이 없습니다.<br>기간이나 필터를 넓혀 보세요.</li>';
  } else {
    const openIds = new Set(state.panes.map((p) => p.item?.id).filter(Boolean));
    ul.innerHTML = list.slice(0, 1500).map((it) => `
      <li class="item ${it.read ? 'read' : ''} ${openIds.has(it.id) ? 'active' : ''}" data-id="${esc(it.id)}">
        <input type="checkbox" ${state.checked.has(it.id) ? 'checked' : ''} title="체크해서 여러 개를 한 번에 열기">
        <div class="body">
          <div class="title">${esc(it.title)}</div>
          <div class="meta">
            ${isNew(it) ? '<span class="badge new">NEW</span>' : ''}
            <span class="badge agency">${esc(it.agency)}</span>
            <span>${esc(it.board)}</span>
            <span>${esc(it.date || '날짜 없음')}</span>
            ${(it.keywords || []).map((k) => `<span class="badge kw">${esc(k)}</span>`).join('')}
            ${whereOf(it).filter((w) => w !== '제목').map((w) => `<span class="badge where" title="${esc(w)}">${esc(w.startsWith('첨부:') ? `첨부 ${w.slice(3)}` : w)}</span>`).join('')}
            ${it.processed ? `<span class="badge done" data-folder="${esc(it.processed)}" title="가공 폴더 열기">가공됨</span>` : ''}
          </div>
        </div>
      </li>`).join('');
  }
  updateCheckedButton();
}

function updateCheckedButton() {
  const n = state.checked.size;
  const btn = $('#btnOpenChecked');
  btn.disabled = n === 0;
  btn.textContent = n ? `체크한 글 ${Math.min(n, MAX_PANES)}개 분할로 열기` : '체크한 글 분할로 열기';
  $('#btnMake').disabled = n === 0 || state.making;
  $('#btnMake').textContent = n ? `체크한 글 ${n}개 가공` : '체크한 글 가공';
}

$('#items').addEventListener('click', (e) => {
  const li = e.target.closest('.item');
  if (!li) return;
  const id = li.dataset.id;
  if (e.target.matches('.badge.done')) { api.openPath(e.target.dataset.folder); return; }
  if (e.target.matches('input[type=checkbox]')) {
    if (e.target.checked) state.checked.add(id); else state.checked.delete(id);
    updateCheckedButton();
    return;
  }
  openInPane(state.focus, state.data.items[id], true);
});

['#fText', '#fAgency', '#fBoard', '#fKeyword', '#fWhere', '#fPeriod', '#fNew', '#fUnread'].forEach((s) => $(s).addEventListener('input', renderList));
$('#fGroup').addEventListener('input', () => { refreshAgencyOptions(); renderList(); });

$('#btnOpenChecked').addEventListener('click', () => {
  const ids = itemsArrayOrdered().filter((id) => state.checked.has(id)).slice(0, MAX_PANES);
  const need = Object.keys(LAYOUTS).map(Number).find((n) => n >= ids.length) || MAX_PANES;
  if (need > state.layout) setLayout(need);
  ids.forEach((id, i) => openInPane(i, state.data.items[id], false));
  state.focus = ids.length % state.layout;
  state.checked.clear();
  renderPaneFocus();
  renderList();
});

// 화면에 보이는 순서대로 체크한 글을 연다
function itemsArrayOrdered() { return Array.from(new Set([...filteredItems(), ...itemsArray()].map((i) => i.id))); }

$('#btnMarkRead').addEventListener('click', async () => {
  const ids = filteredItems().filter((i) => !i.read).map((i) => i.id);
  if (!ids.length) return;
  state.data = await api.updateItems(ids, { read: true });
  renderList();
});

// ---------- 미리보기 칸 ----------
function buildPanes() {
  const grid = $('#grid');
  for (let i = 0; i < MAX_PANES; i += 1) {
    const el = document.createElement('div');
    el.className = 'pane';
    el.innerHTML = `
      <div class="pane-head">
        <span class="no">${i + 1}</span>
        <span class="ptitle">비어 있음</span>
        <button class="b-back ghost" title="뒤로">◀</button>
        <button class="b-reload ghost" title="새로고침">↻</button>
        <button class="b-ext ghost" title="기본 브라우저로 열기">브라우저</button>
        <button class="b-make ghost" title="이 글을 폴더로 받아 AI 가공글 초안 만들기">가공</button>
        <button class="b-close ghost" title="이 칸 비우기">✕</button>
      </div>
      <div class="pane-body"><div class="pane-empty">목록에서 글을 누르면<br>여기에 열립니다</div></div>`;
    const pane = { el, webview: null, item: null };
    el.addEventListener('mousedown', () => { state.focus = i; renderPaneFocus(); });
    el.querySelector('.b-reload').addEventListener('click', () => pane.webview?.reload());
    el.querySelector('.b-back').addEventListener('click', () => { if (pane.webview?.canGoBack()) pane.webview.goBack(); });
    el.querySelector('.b-ext').addEventListener('click', () => {
      const url = pane.webview ? pane.webview.getURL() : pane.item?.link;
      if (url) api.openExternal(url);
    });
    el.querySelector('.b-close').addEventListener('click', (e) => { e.stopPropagation(); clearPane(i); });
    el.querySelector('.b-make').addEventListener('click', () => { if (pane.item) startMake([pane.item.id]); });
    grid.appendChild(el);
    state.panes.push(pane);
  }
}

function openInPane(index, item, advance) {
  if (!item) return;
  const pane = state.panes[index];
  pane.item = item;
  const body = pane.el.querySelector('.pane-body');
  if (!pane.webview) {
    body.innerHTML = '<div class="pane-loading"></div>';
    const wv = document.createElement('webview');
    wv.setAttribute('partition', 'persist:preview');
    wv.setAttribute('allowpopups', '');
    wv.addEventListener('did-start-loading', () => body.querySelector('.pane-loading')?.classList.remove('hidden'));
    wv.addEventListener('did-stop-loading', () => body.querySelector('.pane-loading')?.classList.add('hidden'));
    // 게시판이 띄우는 alert/confirm 창이 앱 전체를 막지 않도록 무시한다
    wv.addEventListener('dom-ready', () => {
      wv.executeJavaScript('window.alert=()=>{};window.confirm=()=>true;void 0').catch(() => {});
      wv.setZoomFactor(state.zoom);
    });
    body.appendChild(wv);
    pane.webview = wv;
  }
  pane.webview.src = item.link;
  pane.el.querySelector('.ptitle').innerHTML = `<small>${esc(item.agency)} · ${esc(item.board)} · ${esc(item.date || '')}</small>${esc(item.title)}`;
  pane.el.querySelector('.ptitle').title = item.title;
  if (!item.read) {
    item.read = true;
    api.updateItems([item.id], { read: true });
  }
  if (advance) state.focus = (index + 1) % state.layout;
  renderPaneFocus();
  renderList();
}

function clearPane(i) {
  const pane = state.panes[i];
  pane.webview?.remove();
  pane.webview = null;
  pane.item = null;
  pane.el.querySelector('.pane-body').innerHTML = '<div class="pane-empty">목록에서 글을 누르면<br>여기에 열립니다</div>';
  pane.el.querySelector('.ptitle').textContent = '비어 있음';
  state.focus = i;
  renderPaneFocus();
  renderList();
}

function renderPaneFocus() {
  state.panes.forEach((p, i) => p.el.classList.toggle('focus', i === state.focus));
  $('#gridHint').textContent = `목록에서 글을 누르면 ${state.focus + 1}번 칸(파란 테두리)에 열리고, 다음 칸으로 넘어갑니다`;
}

function setLayout(n) {
  state.layout = n;
  localStorage.setItem('layout', String(n));
  const [cols, rows] = LAYOUTS[n];
  const grid = $('#grid');
  grid.style.gridTemplateColumns = `repeat(${cols}, minmax(0, 1fr))`;
  grid.style.gridTemplateRows = `repeat(${rows}, minmax(0, 1fr))`;
  state.panes.forEach((p, i) => p.el.classList.toggle('hidden', i >= n));
  if (state.focus >= n) state.focus = 0;
  document.querySelectorAll('#layoutSeg button').forEach((b) => b.classList.toggle('on', Number(b.dataset.n) === n));
  renderPaneFocus();
}

function buildLayoutButtons() {
  const seg = $('#layoutSeg');
  seg.innerHTML = Object.keys(LAYOUTS).map((n) => `<button data-n="${n}" title="${n}분할">${n}</button>`).join('');
  seg.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => setLayout(Number(b.dataset.n))));
}

$('#zoom').value = String(state.zoom);
$('#zoom').addEventListener('change', (e) => {
  state.zoom = Number(e.target.value);
  localStorage.setItem('zoom', String(state.zoom));
  state.panes.forEach((p) => { try { p.webview?.setZoomFactor(state.zoom); } catch { /* 아직 로드 전 */ } });
});

$('#btnClearPanes').addEventListener('click', () => {
  state.panes.forEach((_, i) => clearPane(i));
  state.focus = 0;
  renderPaneFocus();
});

// 목록 너비 조절
(() => {
  const panel = $('#listPanel');
  const saved = Number(localStorage.getItem('listWidth'));
  if (saved) panel.style.width = `${saved}px`;
  const sp = $('#splitter');
  sp.addEventListener('mousedown', (e) => {
    e.preventDefault();
    sp.classList.add('drag');
    // 드래그 중에는 webview가 마우스를 가로채지 않게 막는다
    document.querySelectorAll('webview').forEach((w) => { w.style.pointerEvents = 'none'; });
    const move = (ev) => { panel.style.width = `${Math.max(300, Math.min(ev.clientX, window.innerWidth * 0.7))}px`; };
    const up = () => {
      sp.classList.remove('drag');
      document.querySelectorAll('webview').forEach((w) => { w.style.pointerEvents = ''; });
      localStorage.setItem('listWidth', String(panel.offsetWidth));
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
  });
})();

// ---------- 수집 ----------
function renderLastRun() {
  const r = state.data.lastRun;
  const el = $('#lastRun');
  if (!r) { el.textContent = ''; return; }
  const when = new Date(r.at).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
  el.innerHTML = `마지막 수집 ${esc(when)} · 새 글 <b>${r.added}</b>건`
    + (r.failed ? ` · <a id="lnkErrors">${r.failed}곳 실패</a>` : '')
    + (r.cancelled ? ' · 중지됨' : '');
  $('#lnkErrors')?.addEventListener('click', showErrors);
}

function showErrors() {
  $('#errorList').innerHTML = state.data.lastErrors.map((e) => `<li><b>${esc(e.agency)} ${esc(e.board)}</b> (${esc(e.keyword)}) — ${esc(e.error)}</li>`).join('');
  $('#errors').showModal();
}

api.onProgress((p) => {
  $('#progressBar').style.width = `${Math.round((p.done / p.total) * 100)}%`;
  const phase = p.phase === 'deep' ? '본문·첨부 ' : '제목 ';
  $('#progressText').textContent = `${phase}${p.done}/${p.total} · ${p.agency} ${p.board} ${p.count}건`;
});

$('#btnCrawl').addEventListener('click', async () => {
  if (state.crawling) return;
  state.crawling = true;
  $('#btnCrawl').disabled = true;
  $('#btnCrawl').textContent = '수집 중…';
  $('#btnCancel').classList.remove('hidden');
  $('#progress').classList.remove('hidden');
  $('#progressBar').style.width = '0';
  $('#progressText').textContent = '시작하는 중…';
  try {
    const res = await api.startCrawl();
    if (res?.data) state.data = res.data;
  } finally {
    state.crawling = false;
    $('#btnCrawl').disabled = false;
    $('#btnCrawl').textContent = '수집 시작';
    $('#btnCancel').classList.add('hidden');
    $('#progress').classList.add('hidden');
  }
  refreshFilterOptions();
  renderLastRun();
  renderList();
});

$('#btnCancel').addEventListener('click', () => {
  api.cancelCrawl();
  $('#progressText').textContent = '중지하는 중…';
});

// ---------- 설정 ----------
// 게시판 목록: 교육부·시도교육청 / 시도별 교육지원청 묶음으로 접어서 보여준다
function renderSources() {
  const groups = new Map();
  for (const s of state.sources) {
    const key = s.group === '교육지원청' ? `${s.sido} 교육지원청` : (s.custom ? '직접 추가' : '교육부·시도교육청');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(s);
  }
  const off = new Set(state.settings.disabled);
  const open = new Set([...document.querySelectorAll('#srcList details[open]')].map((d) => d.dataset.key));
  $('#srcList').innerHTML = Array.from(groups.entries()).map(([key, list]) => {
    const on = list.filter((s) => !off.has(s.id)).length;
    return `<details data-key="${esc(key)}" ${open.has(key) ? 'open' : ''}>
      <summary><input type="checkbox" class="grp" ${on === list.length ? 'checked' : ''} ${on && on < list.length ? 'data-mixed="1"' : ''}>${esc(key)}<span class="cnt">${on}/${list.length}개 켜짐</span></summary>
      <div class="grid-in">${list.map((s) => `<label title="${esc(s.url)}"><input type="checkbox" data-id="${esc(s.id)}" ${off.has(s.id) ? '' : 'checked'}> ${esc(s.group === '교육지원청' ? s.agency.replace(/^\S+\s/, '') : s.agency)} ${esc(s.board)}</label>`).join('')}</div>
    </details>`;
  }).join('');
  document.querySelectorAll('#srcList input.grp[data-mixed]').forEach((c) => { c.indeterminate = true; });
}

$('#srcList').addEventListener('click', (e) => {
  if (e.target.matches('summary input.grp')) e.stopPropagation(); // 체크박스 눌러도 접힘 상태는 그대로
});
$('#srcList').addEventListener('change', async (e) => {
  const disabled = new Set(state.settings.disabled);
  if (e.target.matches('input.grp')) {
    const ids = [...e.target.closest('details').querySelectorAll('input[data-id]')].map((c) => c.dataset.id);
    ids.forEach((id) => (e.target.checked ? disabled.delete(id) : disabled.add(id)));
  } else if (e.target.dataset.id) {
    if (e.target.checked) disabled.delete(e.target.dataset.id); else disabled.add(e.target.dataset.id);
  } else return;
  state.settings = await api.saveSettings({ disabled: Array.from(disabled) });
  renderSources();
});

function renderDeep() {
  $('#deepOn').checked = state.settings.deep.enabled;
  $('#deepScope').value = state.settings.deep.scope;
  $('#deepDays').value = String(state.settings.deep.days);
}
['#deepOn', '#deepScope', '#deepDays'].forEach((s) => $(s).addEventListener('change', async () => {
  state.settings = await api.saveSettings({ deep: { enabled: $('#deepOn').checked, scope: $('#deepScope').value, days: Number($('#deepDays').value) } });
  renderDeep();
}));

async function setAllSources(on) {
  state.settings = await api.saveSettings({ disabled: on ? [] : state.sources.map((s) => s.id) });
  renderSources();
}
$('#srcAll').addEventListener('click', () => setAllSources(true));
$('#srcNone').addEventListener('click', () => setAllSources(false));

$('#btnSettings').addEventListener('click', () => {
  renderSources();
  renderDeep();
  renderWriter();
  $('#delayMs').value = state.settings.delayMs;
  $('#settings').showModal();
});
$('#delayMs').addEventListener('change', async (e) => {
  const v = Math.max(200, Math.min(5000, Number(e.target.value) || 400));
  state.settings = await api.saveSettings({ delayMs: v });
  e.target.value = v;
});
$('#btnOpenSources').addEventListener('click', () => api.openSourcesFile());
$('#btnReloadSources').addEventListener('click', async () => {
  state.sources = await api.reloadSources();
  renderSources();
});
$('#btnClearItems').addEventListener('click', async () => {
  if (!confirm('모은 글을 전부 지울까요? 다음 수집 때 다시 모입니다.')) return;
  state.data = await api.clearItems();
  refreshFilterOptions();
  renderLastRun();
  renderList();
});

// ---------- 가공 ----------
const jobRows = new Map();

function renderJobsSummary() {
  const rows = Array.from(jobRows.values());
  const done = rows.filter((r) => r.state !== 'run').length;
  $('#jobsSummary').textContent = state.making ? `${done}/${rows.length} 진행` : `${rows.filter((r) => r.state === 'ok').length}개 완료, ${rows.filter((r) => r.state === 'err').length}개 실패`;
  $('#jobsCancel').classList.toggle('hidden', !state.making);
}

function renderJobRow(id) {
  const r = jobRows.get(id);
  if (!r) return;
  r.el.innerHTML = `<div class="jt" title="${esc(r.title)}">${esc(r.title)}</div>
    <div class="js ${r.state === 'err' ? 'err' : r.state === 'ok' ? 'ok' : ''}">${esc(r.text)}
      ${r.folder ? `<button type="button" class="small" data-folder="${esc(r.folder)}">폴더 열기</button>` : ''}</div>`;
}

async function startMake(ids) {
  if (state.making) return;
  const keys = await api.keyStatus();
  const w = state.settings.writer;
  if (!keys[w.provider]) {
    alert(`${w.provider === 'claude' ? 'Claude' : 'Gemini'} API 키가 없습니다. 설정 → 가공글 작성에서 키를 넣어 주세요.`);
    $('#btnSettings').click();
    return;
  }
  state.making = true;
  updateCheckedButton();
  jobRows.clear();
  const ul = $('#jobList');
  ul.innerHTML = '';
  for (const id of ids) {
    const it = state.data.items[id];
    if (!it) continue;
    const el = document.createElement('li');
    ul.appendChild(el);
    jobRows.set(id, { el, title: `${it.agency} · ${it.title}`, text: '기다리는 중', state: 'run' });
    renderJobRow(id);
  }
  $('#jobs').show();
  renderJobsSummary();
  try {
    const res = await api.makeArticles(ids);
    if (res?.data) state.data = res.data;
  } finally {
    state.making = false;
    for (const r of jobRows.values()) if (r.state === 'run') { r.state = 'err'; r.text = '중지됨'; }
    jobRows.forEach((_, id) => renderJobRow(id));
    state.checked.clear();
    renderJobsSummary();
    renderList();
  }
}

api.onArticleProgress((p) => {
  const r = jobRows.get(p.id);
  if (!r) return;
  if (p.step === '완료') { r.state = 'ok'; r.text = '완료'; r.folder = p.folder; }
  else if (p.step === '실패' || p.step === '중지됨') { r.state = 'err'; r.text = p.error || p.step; }
  else r.text = p.step;
  renderJobRow(p.id);
  renderJobsSummary();
});

$('#btnMake').addEventListener('click', () => {
  const ids = itemsArrayOrdered().filter((id) => state.checked.has(id));
  if (ids.length > 10 && !confirm(`${ids.length}개 글을 가공합니다. 하나에 1~3분쯤 걸리고 무료 등급 한도를 넘을 수 있습니다. 계속할까요?`)) return;
  startMake(ids);
});
$('#jobList').addEventListener('click', (e) => { if (e.target.dataset.folder) api.openPath(e.target.dataset.folder); });
$('#jobsCancel').addEventListener('click', () => { api.cancelArticles(); $('#jobsSummary').textContent = '중지하는 중…'; });
$('#jobsClose').addEventListener('click', () => $('#jobs').close());

// 설정: 가공글 작성
async function renderWriter() {
  const w = state.settings.writer;
  document.querySelectorAll('input[name=wProvider]').forEach((r) => { r.checked = r.value === w.provider; });
  $('#geminiModel').value = w.geminiModel === 'gemini-flash-latest' ? '' : w.geminiModel;
  $('#claudeModel').value = w.claudeModel;
  $('#wWeb').checked = w.webSearch;
  $('#wOutDir').textContent = w.outDir;
  $('#wOutDir').title = w.outDir;
  $('#wGuide').value = w.guide;
  const k = await api.keyStatus();
  for (const which of ['gemini', 'claude']) {
    const el = $(`#${which}KeyState`);
    el.textContent = k[which] ? '저장됨' : '없음';
    el.className = `key-state ${k[which] ? 'ok' : 'no'}`;
  }
}
const saveWriter = async (patch) => { state.settings = await api.saveSettings({ writer: patch }); renderWriter(); };
document.querySelectorAll('input[name=wProvider]').forEach((r) => r.addEventListener('change', () => saveWriter({ provider: r.value })));
$('#geminiModel').addEventListener('change', (e) => saveWriter({ geminiModel: e.target.value.trim() }));
$('#claudeModel').addEventListener('change', (e) => saveWriter({ claudeModel: e.target.value }));
$('#wWeb').addEventListener('change', (e) => saveWriter({ webSearch: e.target.checked }));
$('#wGuide').addEventListener('change', (e) => saveWriter({ guide: e.target.value }));
$('#resetGuide').addEventListener('click', () => saveWriter({ guide: '' }));
$('#chooseOutDir').addEventListener('click', async () => { const p = await api.chooseFolder(); if (p) saveWriter({ outDir: p }); });
$('#openOutDir').addEventListener('click', () => api.openPath(state.settings.writer.outDir));
for (const which of ['gemini', 'claude']) {
  $(`#save${which[0].toUpperCase()}${which.slice(1)}Key`).addEventListener('click', async () => {
    const input = $(`#${which}Key`);
    await api.setKey(which, input.value);
    input.value = '';
    renderWriter();
  });
}
$('#testWriter').addEventListener('click', async () => {
  const box = $('#testResult');
  box.className = 'test-result';
  box.textContent = '확인하는 중…';
  const r = await api.testWriter();
  box.className = `test-result ${r.ok ? 'ok' : 'no'}`;
  box.textContent = r.message + (r.models?.length ? ` · 이 키로 쓸 수 있는 모델: ${r.models.join(', ')}` : '');
  if (r.models?.length) $('#geminiModels').innerHTML = r.models.map((m) => `<option value="${esc(m)}">`).join('');
});
$('#getGeminiKey').addEventListener('click', () => api.openExternal('https://aistudio.google.com/apikey'));
$('#getClaudeKey').addEventListener('click', () => api.openExternal('https://platform.claude.com/settings/keys'));

// ---------- 시작 ----------
(async () => {
  const s = await api.getState();
  state.settings = s.settings;
  state.sources = s.sources;
  state.data = s.data;
  $('#dataDir').textContent = s.dataDir;
  buildPanes();
  buildLayoutButtons();
  setLayout(LAYOUTS[state.layout] ? state.layout : 4);
  renderKeywords();
  refreshFilterOptions();
  renderLastRun();
  renderList();
})();
