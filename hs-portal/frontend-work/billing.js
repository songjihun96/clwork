/* 견적서·영수증 — 세 서비스(우리동네 직업계고·기록해·준비해) 학교 견적서·영수증 발행(2026-12-03).
 *
 * app.js 의 전역(api, esc, state, $, API)을 쓴다. index.html 에서 그 다음에 읽혀야 한다.
 *
 * 번호·기록·PDF 는 우리업무 서버 한 곳에서 만든다. 운영실도 같은 서버를 불러 쓰므로
 * 어느 쪽에서 발행해도 같은 번호 줄에 같은 목록으로 쌓인다.
 * 지우지 않고 '발행 취소'(사유 남김)만 한다 — 이미 학교에 보낸 문서일 수 있어서.
 */

'use strict';

const BILL_SERVICES = [['udj', '우리동네 직업계고'], ['diary', '기록해'], ['readyhae', '준비해'], ['etc', '기타']];
const BILL_PAY = ['계좌 입금', '카드', '현금', '기타'];
const BILL_KIND = { quote: '견적서', receipt: '영수증' };

const billState = {
  kind: '', q: '',            // 목록 거르기
  form: null,                 // 발행 폼(열려 있으면 값)
  srcQ: '', srcList: null,    // 채우기 후보
  schoolList: null,           // 학교 찾기 결과
  made: null,                 // 방금 발행한 문서
};

function billToday() {
  return new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
}

function billEmptyForm(kind = 'quote') {
  return {
    kind, school_name: '', udj_school_id: null, school_address: '', recipient_name: '', recipient_email: '',
    items: [{ service: 'udj', name: '', spec: '', qty: 1, unit_price: 0 }],
    issue_date: billToday(), valid_days: 30, paid_on: kind === 'receipt' ? billToday() : '',
    pay_method: '계좌 입금', note: '', source: '',
  };
}

const billWon = (n) => (Number(n) || 0).toLocaleString('ko-KR') + '원';

async function pageBilling() {
  const qs = new URLSearchParams();
  if (billState.kind) qs.set('kind', billState.kind);
  if (billState.q) qs.set('q', billState.q);
  const docs = await api('/billing/docs?' + qs.toString());
  $('page').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>견적서·영수증</h2>
        <div class="btnrow">
          <button class="primary" type="button" onclick="billOpen('quote')">견적서 발행</button>
          <button class="primary" type="button" onclick="billOpen('receipt')">영수증 발행</button>
        </div></div>
      <p class="muted small" style="margin:0 0 12px">
        <b>우리동네 직업계고 · 기록해 · 준비해</b> 학교 견적서와 영수증을 만듭니다(공급자 특성화고신문, 금액은 부가세 포함).
        운영실에서 발행한 것도 여기 함께 보입니다. 잘못 만든 문서는 지우지 않고 '발행 취소'로 남깁니다.</p>
    </div>
    <div id="billFormBox"></div>
    <div class="card">
      <div class="card-head"><h2>발행한 문서 <span class="muted">${docs.length}건</span></h2></div>
      <form id="billFilter" class="btnrow" style="gap:8px;flex-wrap:nowrap;margin-bottom:10px">
        <select name="kind" style="width:auto;margin:0">
          <option value="">전체</option>
          <option value="quote"${billState.kind === 'quote' ? ' selected' : ''}>견적서</option>
          <option value="receipt"${billState.kind === 'receipt' ? ' selected' : ''}>영수증</option>
        </select>
        <input name="q" type="search" enterkeyhint="search" value="${esc(billState.q)}" placeholder="학교 이름·문서 번호" style="flex:1;min-width:0;margin:0">
        <button class="ghost" type="submit">찾기</button>
      </form>
      <div class="tablewrap"><table class="stack-sm">
        <tr class="head"><th>번호</th><th>종류</th><th>학교</th><th>서비스</th><th style="text-align:right">금액</th><th>날짜</th><th>발행</th><th></th></tr>
        ${docs.map((d) => `<tr${d.canceled ? ' class="bill-canceled"' : ''}>
          <td data-label="번호"><b>${esc(d.doc_no)}</b></td>
          <td data-label="종류"><span class="tag${d.kind === 'receipt' ? ' done' : ''}">${esc(d.kind_label)}</span>
            ${d.canceled ? '<span class="tag p2">취소</span>' : ''}</td>
          <td data-label="학교"><b>${esc(d.school_name)}</b>${d.recipient_name ? `<br><span class="muted small">${esc(d.recipient_name)}</span>` : ''}</td>
          <td data-label="서비스">${esc((d.service_labels || []).join(' · '))}</td>
          <td data-label="금액" style="text-align:right;white-space:nowrap"><b>${billWon(d.total)}</b></td>
          <td data-label="날짜" class="muted" style="white-space:nowrap">${d.kind === 'receipt' ? '받은 날 ' + esc(d.paid_on) : '발행 ' + esc(d.issue_date)}</td>
          <td data-label="발행" class="muted small">${esc(d.issued_by)}${String(d.issued_by).includes(d.issued_via) ? '' : `<br>${esc(d.issued_via)}`}</td>
          <td><div class="btnrow" style="flex-wrap:nowrap">
            <button class="mini" type="button" onclick="billPdf(${d.id}, false)">PDF 보기</button>
            <button class="mini" type="button" onclick="billPdf(${d.id}, true)">받기</button>
            ${d.canceled ? '' : `<button class="mini" type="button" onclick="billCancel(${d.id})">발행 취소</button>`}
          </div>${d.canceled ? `<div class="muted small" style="margin-top:4px">취소: ${esc(d.cancel_reason)} (${esc(d.canceled_by)})</div>` : ''}</td>
        </tr>`).join('') || '<tr><td colspan="8" class="empty">아직 발행한 문서가 없습니다</td></tr>'}
      </table></div>
    </div>`;
  $('billFilter').onsubmit = (ev) => {
    ev.preventDefault();
    billState.kind = ev.target.kind.value;
    billState.q = ev.target.q.value.trim();
    pageBilling();
  };
  $('billFilter').kind.onchange = () => $('billFilter').requestSubmit();
  if (billState.made) drawBillMade();
  else if (billState.form) drawBillForm();
}

function billOpen(kind) {
  billState.form = billEmptyForm(kind);
  billState.srcList = null; billState.schoolList = null; billState.made = null;
  drawBillForm();
  $('billFormBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function billClose() {
  billState.form = null; billState.made = null;
  $('billFormBox').innerHTML = '';
}

// 폼 화면의 값을 billState.form 에 옮긴다(다시 그리기 전에 꼭 부른다).
function billRead() {
  const f = billState.form, el = $('billForm');
  if (!f || !el) return;
  for (const k of ['school_name', 'school_address', 'recipient_name', 'recipient_email', 'issue_date', 'paid_on', 'pay_method', 'note']) {
    if (el[k]) f[k] = el[k].value;
  }
  if (el.valid_days) f.valid_days = Number(el.valid_days.value) || 30;
  f.items = [...el.querySelectorAll('.bill-item')].map((row) => ({
    service: row.querySelector('[data-k=service]').value,
    name: row.querySelector('[data-k=name]').value,
    spec: row.querySelector('[data-k=spec]').value,
    qty: Number(row.querySelector('[data-k=qty]').value) || 0,
    unit_price: Number(String(row.querySelector('[data-k=unit_price]').value).replace(/[^\d]/g, '')) || 0,
  }));
}

function billTotal() {
  const f = billState.form;
  return f.items.reduce((s, it) => s + (Number(it.qty) || 0) * (Number(it.unit_price) || 0), 0);
}

function drawBillForm() {
  const f = billState.form;
  const isR = f.kind === 'receipt';
  const sl = billState.schoolList, src = billState.srcList;
  const total = billTotal();
  const supply = Math.round(total / 1.1);
  $('billFormBox').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>${BILL_KIND[f.kind]} 발행</h2>
        <div class="btnrow">
          <button class="mini${!isR ? ' on' : ''}" type="button" onclick="billKind('quote')">견적서</button>
          <button class="mini${isR ? ' on' : ''}" type="button" onclick="billKind('receipt')">영수증</button>
        </div></div>

      <details class="bill-src"${src ? ' open' : ''}>
        <summary>신청·계약에서 불러오기 <span class="muted small">매출표 시트 · 우리동네 직업계고 플랜 신청 · 기록해 좌석 신청 · 준비해 이용권 신청</span></summary>
        <form id="billSrcSearch" class="btnrow" style="gap:8px;flex-wrap:nowrap;margin-top:10px">
          <input name="q" type="search" enterkeyhint="search" value="${esc(billState.srcQ)}" placeholder="학교 이름 (비우면 최근 것)" style="flex:1;min-width:0;margin:0">
          <button class="ghost" type="submit">찾기</button>
        </form>
        ${src === null ? '' : src.length ? `<div class="pick-list">
          ${src.map((s, i) => `<button type="button" class="pick-item" onclick="billFill(${i})">
            <span class="body"><span class="tag">${esc(s.src_label)}</span> <b>${esc(s.title)}</b>
              <span class="meta">${esc(s.status || '')}</span></span>
            <span class="go">채우기 ›</span></button>`).join('')}
        </div>` : '<div class="empty">불러올 신청·계약이 없습니다</div>'}
      </details>

      <form id="billForm" style="margin-top:14px" autocomplete="off">
        <div class="row">
          <label>학교(받는 곳)
            <div class="btnrow" style="gap:8px;flex-wrap:nowrap">
              <input name="school_name" value="${esc(f.school_name)}" required maxlength="120" style="flex:1;min-width:0;margin-top:5px">
              <button class="mini" type="button" onclick="billFindSchool()" style="margin-top:5px">학교 찾기</button>
            </div>
            ${f.udj_school_id ? `<span class="muted small">우리동네 직업계고 학교 #${f.udj_school_id} 와 연결됨 · <a href="#" onclick="billUnlink(event)">연결 끊기</a></span>` : ''}
          </label>
        </div>
        ${sl === null ? '' : sl.length ? `<div class="pick-list" style="margin:-4px 0 12px">
          ${sl.map((s, i) => `<button type="button" class="pick-item" onclick="billPickSchool(${i})">
            <span class="body"><b>${esc(s.name)}</b><span class="meta">${esc(s.address || s.region || '-')}</span></span>
            <span class="go">고르기 ›</span></button>`).join('')}
        </div>` : '<div class="empty" style="padding:6px 0 14px">찾는 학교가 없습니다 — 이름을 그대로 적어도 발행할 수 있습니다</div>'}
        <label>학교 주소 <span class="muted small">(비워도 됩니다)</span>
          <input name="school_address" value="${esc(f.school_address)}" maxlength="200"></label>
        <div class="row">
          <label>담당자 <span class="muted small">(예: 교무부장 홍길동)</span>
            <input name="recipient_name" value="${esc(f.recipient_name)}" maxlength="60"></label>
          <label>담당자 이메일
            <input name="recipient_email" type="email" value="${esc(f.recipient_email)}" maxlength="120"></label>
        </div>

        <div class="bill-items-head muted small">품목 <span>금액은 부가세 포함</span></div>
        <div id="billItems">
          ${f.items.map((it, i) => `<div class="bill-item">
            <select data-k="service" aria-label="서비스">${BILL_SERVICES.map(([k, v]) => `<option value="${k}"${it.service === k ? ' selected' : ''}>${v}</option>`).join('')}</select>
            <input data-k="name" value="${esc(it.name)}" placeholder="품목 (예: 학교 이용권 프리미엄)" maxlength="80" aria-label="품목">
            <input data-k="spec" value="${esc(it.spec)}" placeholder="기간·인원 (예: 1년)" maxlength="60" aria-label="규격">
            <input data-k="qty" type="number" min="1" max="100000" value="${esc(it.qty)}" aria-label="수량" class="bill-qty">
            <input data-k="unit_price" inputmode="numeric" value="${it.unit_price ? Number(it.unit_price).toLocaleString('ko-KR') : ''}" placeholder="단가(원)" aria-label="단가" class="bill-price">
            <span class="bill-amount">${billWon((Number(it.qty) || 0) * (Number(it.unit_price) || 0))}</span>
            <button class="mini" type="button" onclick="billDelItem(${i})" ${f.items.length < 2 ? 'disabled' : ''} aria-label="이 줄 빼기">빼기</button>
          </div>`).join('')}
        </div>
        <div class="btnrow" style="justify-content:space-between;align-items:center;margin:6px 0 14px">
          <button class="mini" type="button" onclick="billAddItem()" ${f.items.length >= 12 ? 'disabled' : ''}>+ 품목 더하기</button>
          <span>합계 <b id="billTotal">${billWon(total)}</b> <span class="muted small" id="billVat">(공급가액 ${billWon(supply)} · 부가세 ${billWon(total - supply)})</span></span>
        </div>

        <div class="row">
          <label>발행일
            <input name="issue_date" type="date" value="${esc(f.issue_date)}"></label>
          ${isR ? `
          <label>받은 날
            <input name="paid_on" type="date" value="${esc(f.paid_on)}" max="${billToday()}" required></label>
          <label>결제 방법
            <select name="pay_method">${BILL_PAY.map((p) => `<option${f.pay_method === p ? ' selected' : ''}>${p}</option>`).join('')}</select></label>`
          : `
          <label>유효 기간(일)
            <input name="valid_days" type="number" min="1" max="365" value="${esc(f.valid_days)}"></label>`}
        </div>
        <label>비고 <span class="muted small">(문서 아래에 그대로 찍힙니다)</span>
          <textarea name="note" rows="2" maxlength="500">${esc(f.note)}</textarea></label>
        ${f.source ? `<p class="muted small" style="margin:-4px 0 10px">불러온 곳: ${esc(f.source)}</p>` : ''}
        <p class="err" id="billErr" hidden></p>
        <div class="issue-actions">
          <button class="ghost" type="button" onclick="billClose()">닫기</button>
          <button class="primary" type="submit">${BILL_KIND[f.kind]} 발행</button>
        </div>
      </form>
    </div>`;

  $('billSrcSearch').onsubmit = async (ev) => {
    ev.preventDefault();
    billRead();
    billState.srcQ = ev.target.q.value.trim();
    try { billState.srcList = await api('/billing/sources?q=' + encodeURIComponent(billState.srcQ)); } catch (e) { alert(e.message); return; }
    drawBillForm();
  };
  $('billForm').school_name.onkeydown = (ev) => {
    if (ev.key === 'Enter') { ev.preventDefault(); billFindSchool(); }
  };
  // 품목 줄 값이 바뀌면 그 줄 금액·합계만 다시 쓴다(다시 그리면 입력 중 커서가 날아간다).
  $('billItems').oninput = () => {
    billRead();
    $('billItems').querySelectorAll('.bill-item').forEach((row, i) => {
      const it = billState.form.items[i];
      row.querySelector('.bill-amount').textContent = billWon(it.qty * it.unit_price);
    });
    const t = billTotal(), s = Math.round(t / 1.1);
    $('billTotal').textContent = billWon(t);
    $('billVat').textContent = `(공급가액 ${billWon(s)} · 부가세 ${billWon(t - s)})`;
  };
  $('billItems').querySelectorAll('.bill-price').forEach((inp) => {
    inp.onblur = () => {
      const n = Number(String(inp.value).replace(/[^\d]/g, ''));
      inp.value = n ? n.toLocaleString('ko-KR') : '';
    };
  });
  $('billForm').onsubmit = billSubmit;
}

function billKind(kind) {
  billRead();
  const f = billState.form;
  f.kind = kind;
  if (kind === 'receipt' && !f.paid_on) f.paid_on = billToday();
  drawBillForm();
}

function billAddItem() {
  billRead();
  const last = billState.form.items[billState.form.items.length - 1];
  billState.form.items.push({ service: last ? last.service : 'udj', name: '', spec: '', qty: 1, unit_price: 0 });
  drawBillForm();
}

function billDelItem(i) {
  billRead();
  billState.form.items.splice(i, 1);
  drawBillForm();
}

function billUnlink(ev) {
  ev.preventDefault();
  billRead();
  billState.form.udj_school_id = null;
  drawBillForm();
}

async function billFindSchool() {
  billRead();
  const q = billState.form.school_name.trim();
  if (q.length < 2) { alert('학교 이름을 두 글자 이상 적어 주세요.'); return; }
  try { billState.schoolList = await api('/billing/schools?q=' + encodeURIComponent(q)); } catch (e) { alert(e.message); return; }
  drawBillForm();
}

function billPickSchool(i) {
  billRead();
  const s = billState.schoolList[i];
  Object.assign(billState.form, { school_name: s.name, udj_school_id: s.id, school_address: s.address || billState.form.school_address });
  billState.schoolList = null;
  drawBillForm();
}

function billFill(i) {
  billRead();
  const s = billState.srcList[i], f = billState.form;
  Object.assign(f, {
    school_name: s.school_name || '', udj_school_id: s.udj_school_id || null, school_address: s.school_address || '',
    recipient_name: s.recipient_name || '', recipient_email: s.recipient_email || '',
    items: (s.items && s.items.length ? s.items : f.items).map((it) => ({ ...it })),
    source: s.source || '',
  });
  if (f.kind === 'receipt' && s.paid_on) f.paid_on = s.paid_on;
  billState.srcList = null; billState.schoolList = null;
  drawBillForm();
  if (f.kind === 'receipt' && !s.paid_on) {
    alert('아직 입금이 확인되지 않은 신청입니다. 영수증이라면 받은 날을 직접 넣어 주세요.');
  }
}

async function billSubmit(ev) {
  ev.preventDefault();
  billRead();
  const f = billState.form, err = $('billErr');
  err.hidden = true;
  const items = f.items.filter((it) => it.name.trim() || it.unit_price);
  const bad = items.find((it) => !it.name.trim() || it.qty < 1);
  if (!f.school_name.trim()) { err.textContent = '학교 이름을 넣어 주세요.'; err.hidden = false; return; }
  if (!items.length || bad) { err.textContent = '품목 이름과 수량을 확인해 주세요.'; err.hidden = false; return; }
  const total = items.reduce((s, it) => s + it.qty * it.unit_price, 0);
  if (!total) { err.textContent = '금액이 0원입니다. 단가를 넣어 주세요.'; err.hidden = false; return; }
  const body = {
    kind: f.kind, school_name: f.school_name.trim(), udj_school_id: f.udj_school_id,
    school_address: f.school_address.trim(), recipient_name: f.recipient_name.trim(), recipient_email: f.recipient_email.trim(),
    items: items.map((it) => ({ service: it.service, name: it.name.trim(), spec: it.spec.trim(), qty: it.qty, unit_price: it.unit_price })),
    issue_date: f.issue_date, note: f.note.trim(), source: f.source,
  };
  if (f.kind === 'receipt') Object.assign(body, { paid_on: f.paid_on, pay_method: f.pay_method });
  else body.valid_days = f.valid_days;
  const msg = `${BILL_KIND[f.kind]}를 발행할까요?\n\n${body.school_name}\n합계 ${billWon(total)}`
    + (f.kind === 'receipt' ? `\n받은 날 ${f.paid_on} · ${f.pay_method}` : '');
  if (!confirm(msg)) return;
  const btn = ev.target.querySelector('button[type=submit]');
  btn.disabled = true;
  try {
    billState.made = await api('/billing/docs', { method: 'POST', body: JSON.stringify(body) });
  } catch (e) {
    err.textContent = e.message; err.hidden = false; btn.disabled = false;
    return;
  }
  billState.form = null;
  await pageBilling();
  $('billFormBox').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function drawBillMade() {
  const d = billState.made;
  $('billFormBox').innerHTML = `
    <div class="card">
      <div class="card-head"><h2>${esc(d.kind_label)}를 발행했습니다</h2></div>
      <div class="tablewrap"><table class="kv-sm">
        <tr><th style="width:120px">번호</th><td><b>${esc(d.doc_no)}</b></td></tr>
        <tr><th>학교</th><td>${esc(d.school_name)}${d.recipient_name ? ` · ${esc(d.recipient_name)}` : ''}</td></tr>
        <tr><th>합계</th><td><b>${billWon(d.total)}</b> <span class="muted small">(공급가액 ${billWon(d.supply)} · 부가세 ${billWon(d.vat)})</span></td></tr>
        <tr><th>${d.kind === 'receipt' ? '받은 날' : '유효 기간'}</th><td>${d.kind === 'receipt' ? `${esc(d.paid_on)} · ${esc(d.pay_method)}` : `${esc(d.issue_date)} ~ ${esc(d.valid_until)}`}</td></tr>
      </table></div>
      <div class="issue-actions">
        <button class="ghost" type="button" onclick="billClose()">닫기</button>
        <button class="ghost" type="button" onclick="billPdf(${d.id}, true)">PDF 받기</button>
        <button class="primary" type="button" onclick="billPdf(${d.id}, false)">PDF 보기</button>
      </div>
    </div>`;
}

async function billPdf(id, download) {
  // 새 창을 먼저 열어 둬야 휴대폰·사파리에서 팝업으로 막히지 않는다.
  const win = download ? null : window.open('', '_blank');
  try {
    const r = await fetch(`${API}/billing/docs/${id}/pdf`, { headers: { Authorization: 'Bearer ' + state.token } });
    if (!r.ok) {
      let m = 'PDF 를 만들지 못했습니다.';
      try { m = (await r.json()).detail || m; } catch (_) { /* 본문 없음 */ }
      throw new Error(m);
    }
    const cd = r.headers.get('Content-Disposition') || '';
    const mm = cd.match(/filename\*=UTF-8''([^;]+)/);
    const name = mm ? decodeURIComponent(mm[1]) : `문서_${id}.pdf`;
    const url = URL.createObjectURL(await r.blob());
    if (win) {
      win.location.href = url;
    } else {
      const a = document.createElement('a');
      a.href = url; a.download = name;
      document.body.appendChild(a); a.click(); a.remove();
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (e) {
    if (win) win.close();
    alert(e.message);
  }
}

async function billCancel(id) {
  const reason = prompt('발행 취소 사유를 적어 주세요(두 글자 이상).\n취소해도 목록과 번호는 남습니다.');
  if (reason === null) return;
  if (reason.trim().length < 2) { alert('사유를 두 글자 이상 적어 주세요.'); return; }
  try {
    await api(`/billing/docs/${id}/cancel`, { method: 'POST', body: JSON.stringify({ reason: reason.trim() }) });
  } catch (e) { alert(e.message); return; }
  if (billState.made && billState.made.id === id) billState.made = null;
  pageBilling();
}
