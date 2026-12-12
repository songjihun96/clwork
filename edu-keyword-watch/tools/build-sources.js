// discover 결과를 앱이 읽는 src/sources.offices.json으로 만든다.
const fs = require('fs');
const path = require('path');
const read = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, f), 'utf8'));

// 나중에 다시 돌린 결과가 앞의 것을 덮어쓴다
const byName = new Map();
for (const f of ['discovered-all.json', 'discovered-seoul-cb.json', 'discovered-partial.json']) {
  if (!fs.existsSync(path.join(__dirname, f))) continue;
  for (const o of read(f)) if (o.boards.length || !byName.has(o.agency)) byName.set(o.agency, o);
}

const out = [];
for (const o of byName.values()) {
  for (const b of o.boards) {
    const s = { id: `ofc:${o.agency}:${b.board}`, group: '교육지원청', sido: o.sido, agency: o.agency, board: b.board, url: b.url };
    if (b.post) s.post = b.post;
    out.push(s);
  }
}

// JSON으로 목록을 주는 대전 지원청·논산계룡 (검색이 안 돼 최근 목록을 거른다)
const jsonBoard = (sido, agency, host, menu, board) => ({
  id: `ofc:${agency}:${board}`, group: '교육지원청', sido, agency, board,
  url: `https://${host}/home/board/ajax/list.do?menu_cd=${menu}`, post: 'currentPage=1&searchData=title&searchText=',
  json: { list: 'brdList', title: 'title', date: 'write_dt', link: `https://${host}/home/board/brdDetail.do?menu_cd=${menu}&num={num}`, page: `https://${host}/home/board/brdList.do?menu_cd=${menu}` },
});
out.push(jsonBoard('대전', '대전 동부', 'www.djdbe.go.kr', '000148', '공지사항'));
out.push(jsonBoard('대전', '대전 서부', 'www.djsbe.go.kr', '000056', '공지사항'));
out.push(jsonBoard('대전', '대전 서부', 'www.djsbe.go.kr', '000091', '알림'));
out.push(jsonBoard('충남', '충남 논산계룡', 'www.cnnse.go.kr', '000199', '공지사항'));

const seen = new Set();
const final = out.filter((s) => !seen.has(s.id) && seen.add(s.id));
fs.writeFileSync(path.join(__dirname, '..', 'src', 'sources.offices.json'), JSON.stringify(final, null, 1));
console.log('boards', final.length, 'offices', new Set(final.map((s) => s.agency)).size);
