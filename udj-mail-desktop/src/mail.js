// IMAP(받기)·SMTP(보내기) 연결 관리
const { ImapFlow } = require('imapflow');
const { simpleParser } = require('mailparser');
const nodemailer = require('nodemailer');
const MailComposer = require('nodemailer/lib/mail-composer');
const fs = require('fs');
const path = require('path');
const store = require('./store');
const { clean, textToHtml } = require('./sanitize');

const silentLogger = { debug() {}, info() {}, warn() {}, error() {} };

function imapClient(acc, pass) {
  return new ImapFlow({
    host: acc.imapHost,
    port: acc.imapPort,
    secure: acc.imapPort === 993,
    auth: { user: acc.email, pass },
    logger: silentLogger,
    emitLogs: false,
    tls: { servername: acc.imapHost, minVersion: 'TLSv1.2' },
    socketTimeout: 5 * 60 * 1000,
  });
}

function smtpTransport(acc, pass) {
  const secure = acc.smtpPort === 465;
  return nodemailer.createTransport({
    host: acc.smtpHost,
    port: acc.smtpPort,
    secure,
    requireTLS: !secure,
    auth: { user: acc.email, pass },
    tls: { servername: acc.smtpHost, minVersion: 'TLSv1.2' },
    connectionTimeout: 20000,
  });
}

// ---------------------------------------------------------------- 연결 시험
async function testAccount(input) {
  const acc = {
    email: input.email.trim().toLowerCase(),
    imapHost: input.imapHost || input.email.split('@')[1],
    imapPort: Number(input.imapPort || 993),
    smtpHost: input.smtpHost || input.imapHost || input.email.split('@')[1],
    smtpPort: Number(input.smtpPort || 587),
  };
  const pass = input.password;
  const c = imapClient(acc, pass);
  try {
    await c.connect();
  } catch (e) {
    throw new Error('받는 서버(IMAP) 로그인 실패: ' + friendly(e));
  } finally {
    try { await c.logout(); } catch {}
  }
  try {
    await smtpTransport(acc, pass).verify();
  } catch (e) {
    throw new Error('보내는 서버(SMTP) 로그인 실패: ' + friendly(e));
  }
  return true;
}

function friendly(e) {
  const m = String((e && (e.responseText || e.response || e.message)) || e);
  if (/auth|credential|535|NO \[AUTHENTICATIONFAILED\]/i.test(m)) return '아이디 또는 비밀번호가 맞지 않습니다.';
  if (/ENOTFOUND|EAI_AGAIN/i.test(m)) return '서버 주소를 찾을 수 없습니다.';
  if (/ETIMEDOUT|timeout/i.test(m)) return '서버 연결 시간이 초과됐습니다(방화벽·인터넷 확인).';
  if (/ECONNREFUSED/i.test(m)) return '서버가 연결을 거부했습니다(포트 확인).';
  if (/certificate|CERT/i.test(m)) return '서버 인증서가 맞지 않습니다(서버 이름 확인).';
  return m.slice(0, 200);
}

// ---------------------------------------------------------------- 계정 연결
class AccountConn {
  constructor(acc, onEvent) {
    this.acc = acc;
    this.onEvent = onEvent;
    this.ops = null;
    this.watch = null;
    this.lastUid = 0;
    this.closed = false;
    this.retry = 0;
    this.special = {};
    this.opsReady = null;
  }

  pass() { return store.getPassword(this.acc.id); }

  async getOps() {
    if (this.ops && this.ops.usable) return this.ops;
    if (this.opsReady) return this.opsReady;
    this.opsReady = (async () => {
      const c = imapClient(this.acc, await this.pass());
      c.on('error', () => {});
      await c.connect();
      this.ops = c;
      await this.loadSpecial();
      return c;
    })();
    try { return await this.opsReady; } finally { this.opsReady = null; }
  }

  async loadSpecial() {
    const list = await this.ops.list();
    this.special = {};
    for (const m of list) if (m.specialUse) this.special[m.specialUse] = m.path;
    this.special['\\Inbox'] = 'INBOX';
    this.folderList = list;
  }

  folderOf(use, fallback) { return this.special[use] || fallback; }

  async startWatch() {
    if (this.closed) return;
    try {
      const c = imapClient(this.acc, await this.pass());
      c.on('error', () => {});
      await c.connect();
      const box = await c.mailboxOpen('INBOX');
      this.lastUid = Math.max(this.lastUid, (box.uidNext || 1) - 1);
      this.watch = c;
      this.retry = 0;
      this.onEvent('status', { accountId: this.acc.id, online: true });
      c.on('exists', () => this.checkNew().catch(() => {}));
      c.on('close', () => {
        this.watch = null;
        this.onEvent('status', { accountId: this.acc.id, online: false });
        this.scheduleReconnect();
      });
    } catch (e) {
      this.onEvent('status', { accountId: this.acc.id, online: false, error: friendly(e) });
      this.scheduleReconnect();
    }
  }

  scheduleReconnect() {
    if (this.closed) return;
    const wait = Math.min(300, 5 * 2 ** this.retry++) * 1000;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.startWatch(), wait);
  }

  async checkNew() {
    const c = this.watch;
    if (!c) return;
    const found = [];
    for await (const m of c.fetch({ uid: `${this.lastUid + 1}:*` }, { uid: true, envelope: true, flags: true }, { uid: true })) {
      if (m.uid > this.lastUid) found.push(m);
    }
    if (!found.length) return;
    this.lastUid = Math.max(this.lastUid, ...found.map((m) => m.uid));
    for (const m of found) {
      if (m.flags && m.flags.has('\\Seen')) continue;
      const f = (m.envelope.from || [])[0] || {};
      this.onEvent('newmail', {
        accountId: this.acc.id, email: this.acc.email, folder: 'INBOX', uid: m.uid,
        from: f.name || f.address || '', subject: m.envelope.subject || '(제목 없음)',
      });
    }
  }

  async close() {
    this.closed = true;
    clearTimeout(this.timer);
    for (const c of [this.watch, this.ops]) { try { await c?.logout(); } catch {} }
  }

  // ---------- 폴더
  async folders() {
    const c = await this.getOps();
    await this.loadSpecial();
    const order = ['\\Inbox', '\\Drafts', '\\Sent', '\\Junk', '\\Trash'];
    const out = [];
    for (const m of this.folderList) {
      if (m.flags && m.flags.has('\\Noselect')) continue;
      let unseen = 0;
      try { unseen = (await c.status(m.path, { unseen: true })).unseen || 0; } catch {}
      out.push({ path: m.path, name: m.path === 'INBOX' ? 'INBOX' : m.name, specialUse: m.path === 'INBOX' ? '\\Inbox' : (m.specialUse || ''), unseen });
    }
    out.sort((a, b) => {
      const ia = order.indexOf(a.specialUse), ib = order.indexOf(b.specialUse);
      return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.path.localeCompare(b.path, 'ko');
    });
    return out;
  }

  async createFolder(name) {
    const c = await this.getOps();
    await c.mailboxCreate(name);
    try { await c.mailboxSubscribe(name); } catch {}
    return true;
  }

  // ---------- 목록
  async list(folder, { page = 0, pageSize = 50, query = '' } = {}) {
    const c = await this.getOps();
    const lock = await c.getMailboxLock(folder);
    try {
      let uids;
      if (query) {
        uids = await c.search({ or: [{ subject: query }, { from: query }, { to: query }, { body: query }] }, { uid: true });
      } else {
        uids = await c.search({ all: true }, { uid: true });
      }
      uids = (uids || []).sort((a, b) => b - a);
      const total = uids.length;
      const pick = uids.slice(page * pageSize, (page + 1) * pageSize);
      const items = [];
      if (pick.length) {
        for await (const m of c.fetch(pick, { uid: true, envelope: true, flags: true, internalDate: true, size: true, bodyStructure: true }, { uid: true })) {
          items.push(this.summary(folder, m));
        }
      }
      items.sort((a, b) => b.date - a.date);
      return { total, items };
    } finally {
      lock.release();
    }
  }

  summary(folder, m) {
    const env = m.envelope || {};
    const f = (env.from || [])[0] || {};
    const to = (env.to || []).map((x) => x.name || x.address).join(', ');
    return {
      accountId: this.acc.id, email: this.acc.email, folder, uid: m.uid,
      from: f.name || f.address || '', fromAddr: f.address || '', to,
      subject: env.subject || '(제목 없음)',
      date: (env.date || m.internalDate || new Date(0)).getTime(),
      seen: m.flags ? m.flags.has('\\Seen') : false,
      flagged: m.flags ? m.flags.has('\\Flagged') : false,
      answered: m.flags ? m.flags.has('\\Answered') : false,
      size: m.size || 0,
      hasAttachment: hasAttachment(m.bodyStructure),
    };
  }

  // ---------- 읽기
  async get(folder, uid, { showImages = false } = {}) {
    const c = await this.getOps();
    const lock = await c.getMailboxLock(folder);
    let msg;
    try {
      msg = await c.fetchOne(String(uid), { uid: true, source: true, flags: true }, { uid: true });
      if (!msg) throw new Error('메일을 찾을 수 없습니다(지워졌거나 옮겨짐).');
      if (!msg.flags.has('\\Seen')) await c.messageFlagsAdd(String(uid), ['\\Seen'], { uid: true });
    } finally {
      lock.release();
    }
    const p = await simpleParser(msg.source, { skipImageLinks: true });
    const atts = (p.attachments || []).map((a, i) => ({ ...a, idx: i }));
    let html;
    let blocked = 0;
    if (p.html) {
      let h = p.html;
      for (const a of atts) {
        if (a.cid && a.content) h = h.split(`cid:${a.cid}`).join(`data:${a.contentType};base64,${a.content.toString('base64')}`);
      }
      const r = clean(h, { showImages });
      html = r.html; blocked = r.blocked;
    } else {
      html = textToHtml(p.text || '');
    }
    cache.set(key(this.acc.id, folder, uid), { parsed: p, atts });
    return {
      accountId: this.acc.id, email: this.acc.email, folder, uid,
      subject: p.subject || '(제목 없음)',
      from: addrList(p.from), to: addrList(p.to), cc: addrList(p.cc), replyTo: addrList(p['reply-to'] || p.replyTo),
      date: p.date ? p.date.getTime() : 0,
      messageId: p.messageId || '', references: [].concat(p.references || []),
      html, blockedImages: blocked, text: p.text || '',
      attachments: atts.filter((a) => !(a.related && a.cid)).map((a) => ({ idx: a.idx, filename: a.filename || `첨부${a.idx + 1}`, size: a.size, contentType: a.contentType })),
      auth: authSummary(p.headers),
      dkimDomain: dkimDomain(p.headers),
    };
  }

  async saveAttachment(folder, uid, idx, target) {
    const k = key(this.acc.id, folder, uid);
    if (!cache.has(k)) await this.get(folder, uid);
    const a = cache.get(k).atts.find((x) => x.idx === idx);
    if (!a) throw new Error('첨부파일을 찾을 수 없습니다.');
    fs.writeFileSync(target, a.content);
    return target;
  }

  // ---------- 상태 바꾸기
  async setSeen(folder, uid, seen) {
    const c = await this.getOps();
    const lock = await c.getMailboxLock(folder);
    try {
      if (seen) await c.messageFlagsAdd(String(uid), ['\\Seen'], { uid: true });
      else await c.messageFlagsRemove(String(uid), ['\\Seen'], { uid: true });
    } finally { lock.release(); }
  }

  async addFlag(folder, uid, flag) {
    const c = await this.getOps();
    const lock = await c.getMailboxLock(folder);
    try { await c.messageFlagsAdd(String(uid), [flag], { uid: true }); } finally { lock.release(); }
  }

  async move(folder, uid, target) {
    const c = await this.getOps();
    const lock = await c.getMailboxLock(folder);
    try { await c.messageMove(String(uid), target, { uid: true }); } finally { lock.release(); }
  }

  async remove(folder, uid) {
    const trash = this.folderOf('\\Trash', 'Trash');
    if (folder === trash) {
      const c = await this.getOps();
      const lock = await c.getMailboxLock(folder);
      try { await c.messageDelete(String(uid), { uid: true }); } finally { lock.release(); }
      return 'deleted';
    }
    await this.move(folder, uid, trash);
    return 'trash';
  }

  async junk(folder, uid) {
    await this.move(folder, uid, this.folderOf('\\Junk', 'Junk'));
  }

  // ---------- 보내기
  async send(draft) {
    const acc = this.acc;
    const pass = await this.pass();
    const from = acc.name ? { name: acc.name, address: acc.email } : acc.email;
    const text = draft.body + (acc.signature ? `\n\n-- \n${acc.signature}` : '') + (draft.quote ? `\n\n${draft.quote}` : '');
    const attachments = [];
    for (const f of draft.files || []) attachments.push({ filename: path.basename(f), path: f });
    if (draft.forward) {
      const k = key(acc.id, draft.forward.folder, draft.forward.uid);
      if (!cache.has(k)) await this.get(draft.forward.folder, draft.forward.uid);
      for (const a of cache.get(k).atts) {
        if (a.related && a.cid) continue;
        attachments.push({ filename: a.filename || 'attachment', content: a.content, contentType: a.contentType });
      }
    }
    const opts = {
      from, to: draft.to, cc: draft.cc || undefined, bcc: draft.bcc || undefined,
      subject: draft.subject || '', text,
      inReplyTo: draft.inReplyTo || undefined,
      references: draft.references && draft.references.length ? draft.references : undefined,
      attachments,
      headers: { 'X-Mailer': '우리동네 메일 PC' },
    };
    const raw = await new MailComposer(opts).compile().build();
    const rcpts = [].concat(splitAddrs(draft.to), splitAddrs(draft.cc), splitAddrs(draft.bcc));
    if (!rcpts.length) throw new Error('받는 사람을 입력하세요.');
    const t = smtpTransport(acc, pass);
    try {
      await t.sendMail({ envelope: { from: acc.email, to: rcpts }, raw });
    } catch (e) {
      throw new Error('보내기 실패: ' + friendly(e));
    }
    // 보낸편지함에 저장 (실패해도 발송은 된 상태)
    let savedToSent = true;
    try {
      const c = await this.getOps();
      // bcc 는 보낸편지함 사본에도 남지 않게 raw 그대로(nodemailer 가 Bcc 머리글을 넣지 않음)
      await c.append(this.folderOf('\\Sent', 'Sent'), raw, ['\\Seen']);
    } catch { savedToSent = false; }
    if (draft.replyTo) try { await this.addFlag(draft.replyTo.folder, draft.replyTo.uid, '\\Answered'); } catch {}
    if (draft.forward) try { await this.addFlag(draft.forward.folder, draft.forward.uid, '$Forwarded'); } catch {}
    return { ok: true, savedToSent };
  }
}

const cache = new Map();
function key(a, f, u) { return `${a}|${f}|${u}`; }
setInterval(() => { if (cache.size > 40) cache.clear(); }, 10 * 60 * 1000).unref?.();

function splitAddrs(s) {
  if (!s) return [];
  return String(s).split(/[,;]/).map((x) => x.trim()).filter(Boolean).map((x) => {
    const m = x.match(/<([^>]+)>/);
    return (m ? m[1] : x).trim();
  });
}

function addrList(a) {
  if (!a) return [];
  const arr = Array.isArray(a) ? a : [a];
  return arr.flatMap((x) => x.value || []).map((v) => ({ name: v.name || '', address: v.address || '' }));
}

function hasAttachment(bs) {
  if (!bs) return false;
  if (bs.disposition === 'attachment') return true;
  if (bs.disposition === 'inline' && bs.type && !/^text\//.test(bs.type) && bs.dispositionParameters && bs.dispositionParameters.filename) return true;
  return (bs.childNodes || []).some(hasAttachment);
}

function authSummary(headers) {
  const ar = headers && headers.get('authentication-results');
  const s = [].concat(ar || []).map((x) => (typeof x === 'string' ? x : x.value || '')).join(' ');
  const pick = (k) => { const m = s.match(new RegExp(k + '=(\\w+)', 'i')); return m ? m[1].toLowerCase() : ''; };
  return { spf: pick('spf'), dkim: pick('dkim'), dmarc: pick('dmarc') };
}

function dkimDomain(headers) {
  const v = headers && headers.get('dkim-signature');
  const s = [].concat(v || []).map((x) => (typeof x === 'string' ? x : (x.value || '') + ' ' + JSON.stringify(x.params || {}))).join(' ');
  const m = s.match(/\bd"?\s*[:=]\s*"?([a-z0-9.-]+)/i);
  return m ? m[1].toLowerCase() : '';
}

module.exports = { AccountConn, testAccount, friendly };
