// 가공글 초안 작성: Gemini(무료 등급) 또는 Claude API. 둘 다 웹 검색으로 배경을 보탤 수 있다.
const Anthropic = require('@anthropic-ai/sdk');
const { GoogleGenAI, ApiError: GeminiApiError } = require('@google/genai');

const DEFAULT_GUIDE = `당신은 직업계고(특성화고·마이스터고) 분야를 오래 취재한 교육 전문 기자다.
교육부·교육청이 낸 자료를 바탕으로 학생·학부모·교사가 맥락까지 이해할 수 있는 해설 기사 초안을 쓴다.
이 초안은 편집자가 2차 수정을 거쳐 내보낸다.

- 사실은 제공된 원문·첨부 자료에 있는 것만 쓴다. 숫자·날짜·기관명·학교명은 자료에 있는 그대로 옮긴다.
- 자료에 없는 배경지식이나 웹에서 찾은 정보를 쓸 때는 어디서 온 내용인지 밝히고, 확실하지 않으면 문장 끝에 [확인 필요]를 붙인다.
- 원문에 없는 발언이나 인용을 만들지 않는다.
- 보도자료의 홍보성 표현은 그대로 옮기지 말고 사실 위주로 바꾼다.
- 비판적 시각은 근거가 있는 질문이나 쟁점으로 쓰고, 단정하지 않는다. 학생·학부모·현장 교사 입장에서 생길 수 있는 우려를 짚는다.
- 다른 시도나 과거 자료와 비교할 때는 함께 받은 '관련 자료' 목록을 근거로 쓰고, 제목만 받은 자료는 제목에서 알 수 있는 범위만 쓴다.
- 문체는 기사체(~다)로, 쉬운 말과 짧은 문단을 쓴다. 본문은 1,500~2,500자.`;

const FORMAT = `아래 마크다운 구조를 그대로 지켜서 초안만 출력한다(설명이나 인사말 없이).

# 제목(안)
### 부제(안)
리드 문단 2~3문장

## 무엇이 발표됐나
## 배경
## 다른 자료와 비교
## 짚어볼 점
## 앞으로

---
## 확인이 필요한 부분
- (편집자가 사실 확인해야 할 문장·숫자·추정을 목록으로)
## 참고한 자료
- (원문, 첨부파일 이름, 관련 자료, 웹 출처를 목록으로)`;

class WriterError extends Error {}

// ---------- Gemini ----------
const sleep = (ms, signal) => new Promise((resolve, reject) => {
  const t = setTimeout(resolve, ms);
  signal?.addEventListener('abort', () => { clearTimeout(t); reject(new Error('중지됨')); }, { once: true });
});

// 402: 키가 속한 구글 프로젝트가 선불(유료) 결제로 바뀌었는데 잔액이 0 — 모델을 바꿔도 같다
const BILLING_402 = '이 Gemini 키의 프로젝트가 선불(유료) 결제 상태인데 충전 잔액이 없습니다. 무료로 쓰려면 AI Studio에서 결제가 연결되지 않은 새 프로젝트로 키를 새로 만들어 넣거나, 그 프로젝트에 크레딧을 충전하세요.';

// 구글 429 응답 본문에서 어떤 한도에 걸렸는지 뽑는다(모델·한도값·분/일 단위·다시 해도 되는 시간)
function geminiQuota(e) {
  const raw = String(e?.message || '');
  const pick = (re) => re.exec(raw)?.[1] ?? null;
  const text = (pick(/"message"\s*:\s*"((?:[^"\\]|\\.)*)"/) || raw).replace(/\\n/g, ' ').replace(/\\"/g, '"');
  return {
    text: text.replace(/\s+/g, ' ').slice(0, 400),
    limit: pick(/limit:\s*(\d+)/),
    model: pick(/model:\s*([\w.-]+)/),
    retrySec: Number(pick(/retry in ([\d.]+)\s*s/i) || pick(/"retryDelay"\s*:\s*"([\d.]+)s"/) || 0),
    perDay: /PerDay|per day|daily/i.test(raw),
    search: /search|grounding/i.test(raw),
    inputTokens: /input_token/i.test(raw),
  };
}

const quotaLabel = (q) => (q.search ? '검색 연동 한도' : q.inputTokens ? '분당 입력량 한도' : q.perDay ? '하루 요청 수 한도' : '분당 요청 수 한도');

// 분당 입력량 한도에 걸리면 첨부파일 글자를 비율대로 줄인다(원문·관련 자료·지시문은 그대로)
function shrinkInput(user, maxChars) {
  const parts = user.split(/\n(?=## )/);
  const isAtt = (p) => p.startsWith('## 첨부파일:');
  const fixed = parts.filter((p) => !isAtt(p)).reduce((n, p) => n + p.length, 0);
  const attTotal = parts.filter(isAtt).reduce((n, p) => n + p.length, 0);
  if (!attTotal) return user;
  const ratio = Math.max(0.05, Math.min(1, (maxChars - fixed) / attTotal));
  return parts.map((p) => (isAtt(p) && ratio < 1
    ? `${p.slice(0, Math.floor(p.length * ratio))}\n…(무료 한도 때문에 이 첨부는 여기까지만 넘김)` : p)).join('\n');
}

// 이 키로 쓸 수 있는 Flash 계열 모델(글 생성 가능, 이미지·음성·임베딩 제외).
// 무료 등급에 들어갈 가능성이 높은 숫자 버전 정식 모델(일반 → Lite) → latest 별칭 → preview·omni 순, 같은 묶음은 새 버전부터
async function geminiModels(ai) {
  const out = [];
  for await (const m of await ai.models.list()) {
    const name = String(m.name || '').replace(/^models\//, '');
    if (!/flash/i.test(name) || /image|tts|audio|live|embed|vision|robotics|computer/i.test(name)) continue;
    if (m.supportedActions && !m.supportedActions.includes('generateContent')) continue;
    out.push(name);
  }
  const rank = (n) => (/preview|omni|exp/i.test(n) ? 3 : /latest/.test(n) ? 2 : /lite/i.test(n) ? 1 : 0);
  return out.sort((a, b) => rank(a) - rank(b) || b.localeCompare(a, undefined, { numeric: true }));
}

async function writeWithGemini(opts) {
  const { apiKey, model, webSearch, onText, signal } = opts;
  const ai = new GoogleGenAI({ apiKey });
  const first = model || 'gemini-flash-latest';
  const tried = [];
  let fallbacks = null; // 필요할 때만 모델 목록을 받는다
  let lastQuota = null;
  let input = opts.user;
  let shrunk = 0;
  const waitFor = async (q) => {
    const wait = Math.min(70, Math.ceil(q.retrySec || 20)) + 2;
    for (let s = wait; s > 0; s -= 1) { onText?.(`무료 ${quotaLabel(q)} — ${s}초 뒤 다시`); await sleep(1000, signal); }
  };
  for (let mi = 0; mi < 7; mi += 1) {
    let current = first;
    if (mi > 0) {
      if (!fallbacks) {
        try { fallbacks = (await geminiModels(ai)).filter((n) => n !== first); } catch { fallbacks = []; }
      }
      current = fallbacks.shift();
      if (!current) break;
    }
    let search = webSearch;
    let waits = 0;
    for (let attempt = 0; attempt < 6; attempt += 1) {
      try {
        const r = await geminiRun(ai, { ...opts, model: current, user: input }, search);
        const notes = [];
        if (tried.length) notes.push(`${tried.join(', ')}에서 한도에 걸려 ${current}로 썼습니다.`);
        if (webSearch && !search) notes.push('구글 검색 연동 한도에 걸려 검색 없이 썼습니다.');
        if (shrunk) notes.push(`무료 분당 입력량 한도 때문에 첨부파일 글자를 줄여서 넘겼습니다(${opts.user.length.toLocaleString()}자 → ${input.length.toLocaleString()}자). 줄어든 첨부 내용은 초안에 덜 반영됐을 수 있습니다.`);
        if (notes.length) r.note = notes.join(' ');
        return r;
      } catch (e) {
        if (!(e instanceof GeminiApiError)) throw e;
        if (e.status === 400 && /api key/i.test(e.message)) throw new WriterError('Gemini API 키가 올바르지 않습니다. 설정에서 다시 넣어 주세요.');
        if (e.status === 403) throw new WriterError(`Gemini 키 권한 오류(403): ${geminiQuota(e).text}`);
        if (e.status === 402) throw new WriterError(BILLING_402);
        if (e.status === 404) { tried.push(`${current}(없는 모델)`); break; }
        if (e.status === 400 && search) { search = false; continue; } // 검색 연동을 못 쓰는 모델
        if (e.status === 429) {
          const q = geminiQuota(e);
          lastQuota = { ...q, model: q.model || current };
          // 한도 0: 이 키로는 무료로 못 쓰는 모델 → 기다리지 않고 다음 모델
          if (q.limit === '0') { tried.push(`${current}(무료 한도 0)`); break; }
          // 검색 연동 한도: 기다리지 않고 검색 없이
          if (search && q.search) { search = false; continue; }
          // 분당 입력량 한도: 같은 크기로는 또 걸리니 첨부 글자를 줄여서(한도의 60%, 최소 절반씩)
          if (q.inputTokens && !q.perDay && shrunk < 3) {
            const target = Math.min(input.length * 0.5, q.limit ? Number(q.limit) * 0.6 : input.length * 0.5);
            const smaller = shrinkInput(input, target);
            if (smaller.length < input.length) {
              input = smaller;
              shrunk += 1;
              onText?.(`무료 분당 입력량 한도 — 첨부 글자를 줄이는 중 (${input.length.toLocaleString()}자)`);
              await waitFor(q);
              continue;
            }
          }
          // 분당 요청 수 한도: 구글이 알려 준 시간만큼 두 번까지 기다렸다 다시
          if (!q.perDay && waits < 2) { waits += 1; await waitFor(q); continue; }
          tried.push(current);
          break; // 하루 한도 등 → 다른 모델
        }
        if (e.status >= 500 && attempt < 2) { await sleep(5000, signal); continue; }
        throw new WriterError(`Gemini 오류 ${e.status}: ${geminiQuota(e).text}`);
      }
    }
  }
  if (lastQuota) {
    throw new WriterError([
      `Gemini 무료 한도 때문에 글을 쓰지 못했습니다(마지막: ${lastQuota.model}, ${quotaLabel(lastQuota)} ${lastQuota.limit ?? '?'}).`,
      tried.length ? `시도한 모델: ${tried.join(', ')}.` : '',
      lastQuota.perDay ? '내일 다시 하거나 Claude로 바꾸세요.' : '첨부가 적은 글로 해 보거나, 잠시 뒤 다시 하거나, Claude로 바꾸세요.',
      `구글 안내: ${lastQuota.text}`,
    ].filter(Boolean).join(' '));
  }
  throw new WriterError(`쓸 수 있는 Gemini 모델을 찾지 못했습니다(${tried.join(', ')}). 설정 → 연결 시험으로 확인하세요.`);
}

async function geminiRun(ai, { model, system, user, onText, signal }, withSearch) {
  {
    const stream = await ai.models.generateContentStream({
      model,
      contents: [{ role: 'user', parts: [{ text: user }] }],
      config: {
        systemInstruction: system,
        maxOutputTokens: 16000,
        tools: withSearch ? [{ googleSearch: {} }] : undefined,
        abortSignal: signal,
      },
    });
    let text = '';
    const sources = new Map();
    let usage = null;
    for await (const chunk of stream) {
      if (chunk.text) { text += chunk.text; onText?.(text.length); }
      for (const g of chunk.candidates?.[0]?.groundingMetadata?.groundingChunks || []) {
        if (g.web?.uri) sources.set(g.web.uri, g.web.title || g.web.uri);
      }
      if (chunk.usageMetadata) usage = chunk.usageMetadata;
    }
    return { text, sources: Array.from(sources, ([url, title]) => ({ url, title })), usage, model, webSearch: withSearch };
  }
}

// 설정의 "연결 시험": 키가 되는지, 어떤 모델을 쓸 수 있는지, 짧은 요청이 통과하는지
async function testConnection({ provider, apiKey, model }) {
  if (!apiKey) return { ok: false, message: '키가 없습니다.' };
  if (provider === 'claude') {
    try {
      const client = new Anthropic({ apiKey });
      const r = await client.messages.create({
        model: model || 'claude-opus-5-5', max_tokens: 1000, output_config: { effort: 'low' },
        messages: [{ role: 'user', content: '"확인"이라고만 답해.' }],
      });
      return { ok: true, message: `연결됨 (${r.model})` };
    } catch (e) {
      if (e instanceof Anthropic.AuthenticationError) return { ok: false, message: '키가 올바르지 않습니다.' };
      if (e instanceof Anthropic.APIError) return { ok: false, message: `오류 ${e.status}: ${e.message.slice(0, 300)}` };
      return { ok: false, message: e.message };
    }
  }
  const ai = new GoogleGenAI({ apiKey });
  let models = [];
  try { models = await geminiModels(ai); } catch (e) {
    return { ok: false, message: e instanceof GeminiApiError && e.status === 400 ? '키가 올바르지 않습니다.' : `모델 목록을 못 받음: ${geminiQuota(e).text}` };
  }
  const m = model || 'gemini-flash-latest';
  try {
    await ai.models.generateContent({ model: m, contents: '"확인"이라고만 답해.', config: { maxOutputTokens: 200 } });
    return { ok: true, message: `연결됨 (${m})`, models };
  } catch (e) {
    const q = geminiQuota(e);
    if (e.status === 402) return { ok: false, message: `${BILLING_402} (구글 안내: ${q.text})`, models };
    const hint = e.status === 429 ? (q.limit === '0' ? ' — 이 모델은 무료 한도가 0입니다. 아래 목록에서 다른 모델을 고르세요.' : ` — ${q.perDay ? '하루' : '분당'} 한도 ${q.limit ?? '?'}회`) : '';
    return { ok: false, message: `${m}: 오류 ${e.status ?? ''}${hint}. 구글 안내: ${q.text}`, models };
  }
}

// ---------- Claude ----------
async function writeWithClaude({ apiKey, model, webSearch, system, user, onText, signal }) {
  const client = new Anthropic({ apiKey });
  const messages = [{ role: 'user', content: user }];
  const m = model || 'claude-opus-5-5';
  // Haiku 5.5: 거절 시 서버 대체 모델이 없고(fallbacks 보내면 안 됨), 웹 검색은 기본 버전 도구
  const haiku = /haiku/.test(m);
  const tools = webSearch ? [{ type: haiku ? 'web_search_20250305' : 'web_search_20260209', name: 'web_search', max_uses: 5 }] : undefined;
  const fallback = haiku ? {} : { betas: ['server-side-fallback-2026-07-01'], fallbacks: 'default' };
  const sources = new Map();
  let text = '';
  let usage = { input_tokens: 0, output_tokens: 0 };
  let final;
  try {
    // 웹 검색이 길어지면 pause_turn으로 멈추므로 이어서 요청한다(최대 5번)
    for (let turn = 0; turn < 6; turn += 1) {
      const stream = client.beta.messages.stream({
        model: m,
        max_tokens: 64000,
        thinking: { type: 'adaptive' },
        output_config: { effort: 'high' },
        system,
        messages,
        tools,
        // Opus·Sonnet: 안전 분류기가 거절하면 서버가 다른 모델로 이어 쓴다
        ...fallback,
      }, { signal });
      let streamed = 0;
      stream.on('text', (delta) => { streamed += delta.length; onText?.(text.length + streamed); });
      final = await stream.finalMessage();
      usage = { input_tokens: usage.input_tokens + final.usage.input_tokens, output_tokens: usage.output_tokens + final.usage.output_tokens };
      for (const block of final.content) {
        if (block.type === 'text') text += block.text;
        if (block.type === 'web_search_tool_result' && Array.isArray(block.content)) {
          for (const r of block.content) if (r.url) sources.set(r.url, r.title || r.url);
        }
      }
      if (final.stop_reason !== 'pause_turn') break;
      messages.push({ role: 'assistant', content: final.content });
    }
  } catch (e) {
    if (e instanceof Anthropic.AuthenticationError) throw new WriterError('Claude API 키가 올바르지 않습니다. 설정에서 다시 넣어 주세요.');
    if (e instanceof Anthropic.RateLimitError) throw new WriterError('Claude API 사용 한도에 걸렸습니다. 잠시 뒤 다시 해 주세요.');
    if (e instanceof Anthropic.APIError) throw new WriterError(`Claude 오류 ${e.status}: ${e.message.slice(0, 300)}`);
    throw e;
  }
  if (final?.stop_reason === 'refusal') {
    throw new WriterError(`Claude가 이 자료로 글 쓰기를 거절했습니다(${final.stop_details?.category || '사유 없음'}).`);
  }
  const note = final?.stop_reason === 'max_tokens' ? '출력 한도에 걸려 글 끝이 잘렸을 수 있습니다.' : null;
  return { text, sources: Array.from(sources, ([url, title]) => ({ url, title })), usage, model: final?.model || model, webSearch, note };
}

async function writeArticle({ provider, ...opts }) {
  if (!opts.apiKey) throw new WriterError(`${provider === 'claude' ? 'Claude' : 'Gemini'} API 키가 없습니다. 설정 → 가공글 작성에서 넣어 주세요.`);
  return provider === 'claude' ? writeWithClaude(opts) : writeWithGemini(opts);
}

module.exports = { writeArticle, testConnection, geminiQuota, shrinkInput, WriterError, DEFAULT_GUIDE, FORMAT };
