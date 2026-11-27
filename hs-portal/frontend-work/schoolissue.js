/* 학교 계정 발급 — 협력사(특성화고신문)가 다른 학교에 세 서비스 계정을 나눠 준다(2026-11-26).
 *
 * app.js 의 전역(api, esc, state, $)을 쓴다. index.html 에서 그 다음에 읽혀야 한다.
 *
 * 학교 계정 하나(school-{학교ID}@udjschool.kr)로 우리동네 직업계고·기록해·준비해에 다 들어간다.
 * 준비해는 학교가 등록돼 있어야 해서, 처음이면 이용 기간·학과를 같이 받아 등록한다.
 * 준비해 학교 코드는 만들지 않는다 — 총괄이 회원 관리를 열면 저절로 생긴다(2026-11-26).
 * 비밀번호는 발급한 화면에서 한 번만 보인다(서버는 남기지 않는다).
 */

'use strict';

const issueState = { q: '', results: null, picked: null, detail: null, result: null };

function genPassword(len = 10) {
  // 옮겨 적기 쉽게 헷갈리는 글자(0/O, 1/l/I)는 뺀다.
  const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789';
  const buf = new Uint32Array(len);
  crypto.getRandomValues(buf);
  return Array.from(buf, (n) => abc[n % abc.length]).join('');
}

async function pageSchoolIssue() {
  let log = [];
  try { log = await api('/school-issue/log'); } catch (_) { log = []; }
  const r = issueState.results;
  $('page').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>학교 계정 발급</h2></div>
      <p class="muted small" style="margin:0 0 12px">
        학교 계정 하나로 <b>우리동네 직업계고 · 기록해 · 준비해</b>에 모두 로그인할 수 있습니다.
        학교를 찾아 고른 뒤 발급하세요. 이용권(유료 기능)은 여기서 열리지 않습니다.</p>
      <form id="issueSearch" class="btnrow" style="gap:8px;flex-wrap:nowrap">
        <input name="q" type="search" enterkeyhint="search" value="${esc(issueState.q)}" placeholder="학교 이름 (두 글자 이상)" style="flex:1;min-width:0;margin:0" required minlength="2">
        <button class="primary" type="submit">찾기</button>
      </form>
      ${r === null ? '' : r.length ? `<div class="pick-list">
        ${r.map((s) => `<button type="button" class="pick-item${issueState.picked === s.id ? ' on' : ''}" onclick="issuePick(${s.id})">
          <span class="body"><b>${esc(s.name)}</b>
            <span class="meta">${esc(s.region || '-')} · ${esc(s.category || '-')}</span></span>
          <span class="go">고르기 ›</span></button>`).join('')}
      </div>` : '<div class="empty">찾는 학교가 없습니다</div>'}
    </div>
    <div id="issueDetail"></div>
    <div class="card">
      <div class="card-head"><h2>발급 기록 <span class="muted">${log.length}건</span></h2></div>
      <div class="tablewrap"><table class="stack-sm">
        <tr class="head"><th>때</th><th>학교</th><th>계정</th><th>한 일</th><th>준비해</th><th>발급한 사람</th></tr>
        ${log.map((x) => `<tr>
          <td class="muted" data-label="때">${esc(x.at)}</td><td data-label="학교"><b>${esc(x.school_name)}</b></td>
          <td data-label="계정" style="word-break:break-all">${esc(x.email)}</td>
          <td data-label="한 일"><span class="tag">${{ create: '새로 만듦', reset: '비밀번호 다시 정함', keep: '계정 그대로' }[x.action] || esc(x.action)}</span></td>
          <td data-label="준비해">${x.note ? `<span class="muted">${esc(x.note)}</span>`
            : x.readyhae_registered ? '<span class="tag done">학교 등록·연결</span>' : '연결'}</td>
          <td data-label="발급한 사람">${esc(x.by)}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">아직 발급한 학교가 없습니다</td></tr>'}
      </table></div>
    </div>`;
  $('issueSearch').onsubmit = async (ev) => {
    ev.preventDefault();
    issueState.q = ev.target.q.value.trim();
    issueState.results = await api('/school-issue/schools?q=' + encodeURIComponent(issueState.q));
    issueState.picked = null; issueState.detail = null; issueState.result = null;
    pageSchoolIssue();
  };
  if (issueState.result) drawIssueResult();
  else if (issueState.detail) drawIssueForm();
}

async function issuePick(id) {
  issueState.picked = id;
  issueState.result = null;
  issueState.detail = null;
  $('issueDetail').innerHTML = '<div class="card"><div class="empty">학교 정보를 불러오는 중…</div></div>';
  try {
    issueState.detail = await api('/school-issue/schools/' + id);
  } catch (e) {
    $('issueDetail').innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`;
    return;
  }
  drawIssueForm();
  $('issueDetail').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function drawIssueForm() {
  const d = issueState.detail;
  const s = d.school, acc = d.account, rh = d.readyhae || {};
  const rhRegistered = !!rh.registered;
  const majors = rhRegistered ? [] : (rh.majors_hint && rh.majors_hint.length ? rh.majors_hint : s.departments || []);

  const accRow = acc
    ? `<span class="tag done">있음</span> ${esc(acc.email)} <span class="muted">· ${esc((acc.created_at || '').slice(0, 10))} 만듦${acc.is_active ? '' : ' · 중지됨'}${acc.blocked ? ' · 정지됨' : ''}</span>`
    : `<span class="tag p1">아직 없음</span> <span class="muted">${esc(d.email)} 로 새로 만듭니다</span>`;
  const rhRow = rh.error ? `<span class="tag p2">확인 못 함</span> <span class="muted">${esc(rh.error)}</span>`
    : rhRegistered
      ? `<span class="tag done">등록됨</span> 이용 기간 ${esc(rh.period_start || '?')} ~ ${esc(rh.period_end || '?')}
         ${rh.chief ? ` · 총괄 ${esc(rh.chief.email)}` : ''}`
      : '<span class="tag p1">등록 안 됨</span> <span class="muted">발급하면 아래 기간·학과로 등록합니다</span>';

  $('issueDetail').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>${esc(s.name)} <span class="muted">${esc(s.region || '')} ${esc(s.category || '')}</span></h2></div>
      <div class="tablewrap"><table class="kv-sm">
        <tr><th style="width:190px">학교 계정<br><span class="muted small">우리동네 직업계고·기록해</span></th><td>${accRow}</td></tr>
        <tr><th>준비해</th><td>${rhRow}</td></tr>
        ${d.other_accounts.length ? `<tr><th>다른 학교 계정</th><td class="muted">${d.other_accounts.map((a) => esc(a.email)).join(', ')}
          <br>예전에 따로 만든 계정입니다. 여기서는 건드리지 않습니다.</td></tr>` : ''}
      </table></div>

      <form id="issueForm" style="margin-top:14px">
        ${acc ? `
          <label class="check-line"><input type="radio" name="mode" value="keep" checked> 비밀번호 그대로 두기
            <span class="muted small">(학교가 이미 쓰고 있으면 이쪽 — 준비해 연결만 합니다)</span></label>
          <label class="check-line"><input type="radio" name="mode" value="reset"> 비밀번호 다시 정하기
            <span class="muted small">(세 서비스 모두 바뀝니다)</span></label>`
          : '<input type="hidden" name="mode" value="create">'}
        <div id="pwWrap" ${acc ? 'hidden' : ''}>
          <label>비밀번호 <span class="muted small">8자 이상 · 자동으로 만든 값을 그대로 써도 됩니다</span>
            <div class="btnrow pw-line" style="gap:8px">
              <input name="password" value="${esc(genPassword())}" minlength="8" maxlength="64" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" style="flex:1;min-width:0;margin:0;font-family:ui-monospace,Consolas,monospace">
              <button type="button" class="mini" id="pwRegen">다시 만들기</button>
            </div>
          </label>
        </div>
        <label class="check-line"><input type="checkbox" name="readyhae" ${rh.error ? '' : 'checked'}> 준비해에도 연결
          <span class="muted small">${rhRegistered ? '(이미 등록된 학교 — 이 계정을 학교 총괄로 붙입니다)' : '(학교를 준비해에 등록하고 이 계정을 총괄로 붙입니다)'}</span></label>
        ${rhRegistered ? '' : `
        <div id="rhWrap">
          <div class="row">
            <label>준비해 이용 시작 <input type="date" name="period_start" value="${esc(d.default_period.start)}" required></label>
            <label>준비해 이용 끝 <input type="date" name="period_end" value="${esc(d.default_period.end)}" required></label>
          </div>
          <label>학과 <span class="muted small">한 줄에 하나 · 학교 정보에서 가져왔습니다. 고쳐도 됩니다</span>
            <textarea name="majors" rows="${Math.max(3, Math.min(8, majors.length + 1))}">${esc(majors.join('\n'))}</textarea>
          </label>
        </div>`}
        <p id="issueMsg" class="err" hidden></p>
        <div class="issue-actions">
          <button type="button" class="ghost" onclick="issueCancel()">닫기</button>
          <button class="primary" type="submit" id="issueGo">발급하기</button>
        </div>
      </form>
    </div>`;

  const f = $('issueForm');
  const syncPw = () => { if (acc) $('pwWrap').hidden = f.mode.value !== 'reset'; };
  if (acc) f.querySelectorAll('input[name=mode]').forEach((x) => { x.onchange = syncPw; });
  $('pwRegen').onclick = () => { f.password.value = genPassword(); };
  if (!rhRegistered) {
    f.readyhae.onchange = () => {
      $('rhWrap').hidden = !f.readyhae.checked;
      f.period_start.required = f.period_end.required = f.readyhae.checked;
    };
  }
  f.onsubmit = issueSubmit;
}

function issueCancel() {
  issueState.detail = null;
  issueState.picked = null;
  $('issueDetail').innerHTML = '';
}

async function issueSubmit(ev) {
  ev.preventDefault();
  const f = ev.target, d = issueState.detail;
  const mode = f.mode.value;
  const body = {
    mode,
    password: mode === 'keep' ? '' : f.password.value.trim(),
    readyhae: f.readyhae.checked,
    period_start: f.period_start ? f.period_start.value : null,
    period_end: f.period_end ? f.period_end.value : null,
    majors: f.majors ? f.majors.value.split('\n').map((x) => x.trim()).filter(Boolean) : [],
  };
  const msg = $('issueMsg');
  msg.hidden = true;
  if (mode !== 'keep' && body.password.length < 8) {
    msg.textContent = '비밀번호는 8자 이상으로 정해 주세요.'; msg.hidden = false; return;
  }
  if (body.readyhae && !(d.readyhae || {}).registered && !body.majors.length) {
    msg.textContent = '준비해에 등록하려면 학과를 하나 이상 넣어 주세요.'; msg.hidden = false; return;
  }
  const what = { create: '학교 계정을 새로 만들', reset: '학교 계정 비밀번호를 다시 정하', keep: '준비해에 연결하' }[mode];
  const warn = mode === 'reset' ? '\n\n지금 이 학교가 쓰는 비밀번호는 세 서비스 모두에서 더는 안 됩니다.' : '';
  if (!confirm(`${d.school.name} — ${what}까요?${warn}`)) return;
  $('issueGo').disabled = true;
  try {
    issueState.result = await api('/school-issue/schools/' + d.school.id, { method: 'POST', body: JSON.stringify(body) });
    issueState.detail = null;
    await pageSchoolIssue();
    // 휴대폰에서는 결과(안내문)가 화면 아래에 생겨 안 보일 수 있다 — 그쪽으로 내려 준다.
    $('issueDetail').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (e) {
    msg.textContent = e.message; msg.hidden = false;
    $('issueGo').disabled = false;
  }
}

function issueText(r) {
  const rh = r.readyhae;
  const lines = [
    `[${r.school.name}] 학교 계정 안내`,
    '',
    `아이디: ${r.email}`,
    r.password ? `비밀번호: ${r.password}` : '비밀번호: (지금 쓰시는 비밀번호 그대로)',
    '',
    '이 계정 하나로 아래 세 곳에 모두 로그인할 수 있습니다.',
    ...r.sites.map((x) => `- ${x.name}: ${x.url}`),
  ];
  if (rh && rh.registered) {
    lines.push('', '준비해 학교 코드(학생 가입용)는 준비해에 로그인해 학교 관리 → 회원 관리에서 보실 수 있습니다.');
  }
  if (r.password) lines.push('', '처음 로그인하신 뒤 비밀번호를 바꿔 주세요.');
  return lines.join('\n');
}

function drawIssueResult() {
  const r = issueState.result;
  const rh = r.readyhae;
  const text = issueText(r);
  $('issueDetail').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>발급했습니다 — ${esc(r.school.name)}</h2></div>
      ${r.readyhae_error ? `<p class="err" style="margin:0 0 10px">학교 계정은 ${r.mode === 'keep' ? '그대로입니다' : '발급됐지만'} 준비해 연결은 실패했습니다: ${esc(r.readyhae_error)}<br>
        이 상태면 준비해에는 로그인이 안 됩니다. 운영자에게 알려 주세요.</p>` : ''}
      ${rh && rh.created ? `<p class="muted small" style="margin:0 0 10px">준비해에 학교를 새로 등록했습니다
        (이용 기간 ${esc(rh.period_start)} ~ ${esc(rh.period_end)}, 학과 ${rh.majors.length}개).</p>` : ''}
      ${r.password ? '<p class="muted small" style="margin:0 0 10px"><b>비밀번호는 이 화면을 벗어나면 다시 볼 수 없습니다.</b> 지금 복사해 학교에 전달하세요.</p>' : ''}
      <textarea id="issueText" rows="${text.split('\n').length + 1}" readonly style="font-family:ui-monospace,Consolas,monospace">${esc(text)}</textarea>
      <div class="issue-actions" style="margin-top:8px">
        <button class="ghost" onclick="issueDone()">다른 학교 발급</button>
        <button class="primary" id="issueCopy">안내문 복사</button>
      </div>
    </div>`;
  // 휴대폰에서는 긴 줄이 접혀 줄 수가 늘어난다 — 글이 다 보이게 높이를 맞춘다.
  const box = $('issueText');
  box.style.height = (box.scrollHeight + 2) + 'px';
  $('issueCopy').onclick = async () => {
    const t = $('issueText');
    try { await navigator.clipboard.writeText(t.value); }
    catch (_) { t.select(); document.execCommand('copy'); }
    $('issueCopy').textContent = '복사했습니다';
  };
}

function issueDone() {
  issueState.result = null;
  issueState.picked = null;
  $('issueDetail').innerHTML = '';
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
