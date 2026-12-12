// 설정·계정 저장소. 비밀번호는 Windows DPAPI(safeStorage)로 암호화해서만 저장한다.
const { app, safeStorage } = require('electron');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const DEFAULT_TEMPLATES = [
  { id: 't1', title: '문의 접수 확인', body: '안녕하세요.\n문의해 주셔서 감사합니다.\n\n보내 주신 내용을 확인하고 있으며, 확인 후 다시 안내해 드리겠습니다.\n\n감사합니다.' },
  { id: 't2', title: '처리 완료 안내', body: '안녕하세요.\n\n문의하신 내용을 처리했습니다.\n추가로 궁금한 점이 있으면 이 메일로 회신해 주세요.\n\n감사합니다.' },
  { id: 't3', title: '추가 정보 요청', body: '안녕하세요.\n\n정확한 확인을 위해 아래 정보를 보내 주시면 빠르게 도와드리겠습니다.\n- 학교명:\n- 이름(또는 아이디):\n- 문제가 생긴 화면과 시각:\n\n감사합니다.' },
];

const DEFAULT = {
  accounts: [],
  templates: DEFAULT_TEMPLATES,
  settings: { autostart: true, notify: true, showImages: false, closeToTray: true },
};

let data = null;
const file = () => path.join(app.getPath('userData'), 'config.json');

function load() {
  if (data) return data;
  try {
    data = JSON.parse(fs.readFileSync(file(), 'utf-8'));
    data = { ...DEFAULT, ...data, settings: { ...DEFAULT.settings, ...(data.settings || {}) } };
  } catch {
    data = JSON.parse(JSON.stringify(DEFAULT));
  }
  return data;
}

function save() {
  const f = file();
  fs.mkdirSync(path.dirname(f), { recursive: true });
  const tmp = f + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2), 'utf-8');
  fs.renameSync(tmp, f);
}

function publicAccount(a) {
  const { pass, ...rest } = a;
  return rest;
}

function listAccounts() {
  return load().accounts.map(publicAccount);
}

function getAccount(id) {
  const a = load().accounts.find((x) => x.id === id);
  if (!a) throw new Error('계정을 찾을 수 없습니다.');
  return a;
}

async function getPassword(id) {
  const a = getAccount(id);
  if (!(await safeStorage.isAsyncEncryptionAvailable())) throw new Error('이 PC 에서 암호화 저장소를 쓸 수 없습니다.');
  const r = await safeStorage.decryptStringAsync(Buffer.from(a.pass, 'base64'));
  if (r.shouldReEncrypt) {
    a.pass = (await safeStorage.encryptStringAsync(r.result)).toString('base64');
    save();
  }
  return r.result;
}

function hostFor(email) {
  return (email.split('@')[1] || '').toLowerCase();
}

async function upsertAccount(input) {
  load();
  if (!(await safeStorage.isAsyncEncryptionAvailable())) throw new Error('이 PC 에서 비밀번호를 안전하게 저장할 수 없습니다.');
  const email = String(input.email || '').trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) throw new Error('이메일 주소 형식이 아닙니다.');
  let a = input.id ? data.accounts.find((x) => x.id === input.id) : data.accounts.find((x) => x.email === email);
  if (!a) {
    a = { id: crypto.randomUUID(), email };
    data.accounts.push(a);
  }
  a.email = email;
  a.name = String(input.name || '').trim();
  a.imapHost = String(input.imapHost || hostFor(email)).trim();
  a.imapPort = Number(input.imapPort || 993);
  a.smtpHost = String(input.smtpHost || a.imapHost).trim();
  a.smtpPort = Number(input.smtpPort || 587);
  a.signature = input.signature != null ? String(input.signature) : (a.signature || '');
  a.color = a.color || ['#2563eb', '#16a34a', '#d97706', '#9333ea', '#dc2626', '#0891b2'][data.accounts.length % 6];
  if (input.password) a.pass = (await safeStorage.encryptStringAsync(String(input.password))).toString('base64');
  if (!a.pass) throw new Error('비밀번호를 입력하세요.');
  save();
  return publicAccount(a);
}

function removeAccount(id) {
  load();
  data.accounts = data.accounts.filter((x) => x.id !== id);
  save();
}

function getSettings() { return load().settings; }
function setSettings(s) { load(); data.settings = { ...data.settings, ...s }; save(); return data.settings; }
function getTemplates() { return load().templates; }
function setTemplates(list) {
  load();
  data.templates = (list || []).filter((t) => t && t.title).map((t) => ({ id: t.id || crypto.randomUUID(), title: String(t.title), body: String(t.body || '') }));
  save();
  return data.templates;
}

module.exports = { load, listAccounts, getAccount, getPassword, upsertAccount, removeAccount, getSettings, setSettings, getTemplates, setTemplates };
