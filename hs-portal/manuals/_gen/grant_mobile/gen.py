# 선생님 계정·권한 화면 안내(휴대폰용 9:16 PDF) — 캡처는 시험 서버(개발 DB 사본, 가상 학교·가상 선생님).
# 좌표는 촬영본(900px 화면, 3배)을 1/5로 줄인 미리보기 기준.
# 실행: python gen.py <촬영본 폴더> → grant_mobile.html, 그다음 node pdf.cjs → PDF
import sys
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "src"
IMG = HERE / "img"
IMG.mkdir(exist_ok=True)


def crop(name, src, box, marks):
    """box·marks = 미리보기 좌표(x0, y0, x1, y1). marks 의 다섯째 값은 번호('' 이면 테두리만)."""
    x0, y0, x1, y1 = box
    im = Image.open(SRC / src).convert("RGB").crop((x0 * 5, y0 * 5, x1 * 5, y1 * 5))
    w = 1312
    im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    im.save(IMG / f"{name}.jpg", quality=86, optimize=True)
    W, H = x1 - x0, y1 - y0
    spans = []
    for a, b, c, d, n in marks:
        left, top = (a - x0) / W * 100, (b - y0) / H * 100
        ww, hh = (c - a) / W * 100, (d - b) / H * 100
        spans.append(f'<span class="hl" style="left:{left:.2f}%;top:{top:.2f}%;width:{ww:.2f}%;height:{hh:.2f}%"></span>')
        if n:
            spans.append(f'<span class="no" style="left:{left:.2f}%;top:{top:.2f}%">{n}</span>')
    return f'<div class="shot"><img src="img/{name}.jpg" alt="">{"".join(spans)}</div>'


def page(svc, body, n):
    tag = {"udj": "우리동네 직업계고", "dy": "기록해", "rh": "준비해", "": ""}[svc]
    head = f'<div class="top {svc}"><span class="svc">{tag}</span><span class="pg">{n} / 11</span></div>' if svc else ""
    return (f'<section class="page">{head}{body}'
            f'<div class="foot">선생님 계정·권한 화면 안내 · {n} / 11 · 화면은 가상 학교·가상 선생님(시험 서버)</div></section>')


pages = []
# 1 표지
pages.append(page("", """
<div class="cover">
  <div class="kicker">학교 담당자용 · 2026년 12월 3일 기준</div>
  <h1>선생님 계정 만들기<br>·권한 주기</h1>
  <p class="lead">우리동네 직업계고 · 기록해 · 준비해에서 <b>학교(총괄) 계정</b>으로 선생님에게 권한을 주는 방법을 실제 화면으로 보여 드립니다.</p>
  <div class="where">
    <div class="w udj"><b>우리동네 직업계고</b><span>≡ 메뉴 → 학교 관리 → <em>[선생님 계정] 탭</em></span><small>새 이메일은 초대 메일, 가입한 계정은 권한만 · 3쪽</small></div>
    <div class="w dy"><b>기록해</b><span>위쪽 메뉴 <em>[선생님 권한]</em></span><small>가입한 선생님을 찾아 권한·담당 학급, 엑셀로 담당 과목 · 6쪽</small></div>
    <div class="w rh"><b>준비해</b><span>왼쪽 메뉴 맨 위 <em>[선생님 계정·권한]</em></span><small>이메일로 계정을 만들고 볼 수 있는 학과 정하기 · 9쪽</small></div>
  </div>
  <div class="box">
    <b>세 서비스는 같은 계정(이메일)을 씁니다</b>
    <ul>
      <li>기록해 선생님 권한 = 우리동네 직업계고 선생님 권한. 한쪽에서 주면 양쪽 목록에 보이고, 한쪽에서 빼면 둘 다 빠집니다.</li>
      <li>준비해에서 준 총괄·선생님은 기록해에도 학교 계정·선생님으로 따라 들어갑니다.</li>
    </ul>
  </div>
</div>""", 1))

# 2 어디서
pages.append(page("", """
<h2 class="big">어디서 주면 좋을까요?</h2>
<table class="t">
<tr><th>이런 선생님이라면</th><th>여기서</th></tr>
<tr><td>예비 신입생 영상·과제·질문을 관리할 선생님</td><td><b class="c-rh">준비해</b><br>선생님 계정·권한</td></tr>
<tr><td>재학생 일지를 확인할 담임·교과 선생님</td><td><b class="c-dy">기록해</b><br>선생님 권한</td></tr>
<tr><td>교과 선생님 여러 명의 담당 과목을 한 번에</td><td><b class="c-dy">기록해</b><br>담당 과목·엑셀 등록</td></tr>
<tr><td>중학생 문의에 답할 입학 담당, 학과 소개를 맡을 학과 선생님</td><td><b class="c-udj">우리동네 직업계고</b><br>선생님 계정 탭</td></tr>
</table>
<h3>꼭 알아 두세요</h3>
<ul class="pts">
<li><b>기록해</b>는 선생님이 먼저 우리동네 직업계고에 <b>일반 회원가입</b>을 해야 찾을 수 있어요.</li>
<li><b>우리동네 직업계고·준비해</b>는 처음 쓰는 이메일이면 계정을 새로 만들고, 선생님이 메일 링크에서 비밀번호를 정해요(학교도 비밀번호를 몰라요).</li>
<li>이미 쓰는 이메일이면 권한만 더하고, 선생님은 쓰던 비밀번호로 로그인해요.</li>
<li>우리동네 직업계고 선생님 계정 수(총괄 포함): 무료 1명 · 베이직 5명 · 프리미엄 제한 없음.</li>
<li>재학생 인증을 받은 학생 계정, 다른 학교 계정에는 줄 수 없어요.</li>
</ul>""", 2))

# 우리동네 직업계고
pages.append(page("udj", f"""
<h2>① 선생님 계정 탭 열기</h2>
<div class="step"><span class="n">1</span><p>학교 계정으로 로그인 → 오른쪽 위 <b>≡ 메뉴</b> → <b>학교 관리</b></p></div>
{crop("u1_menu", "u0_menu.png", (0, 0, 540, 362), [(505, 5, 533, 33, ""), (5, 228, 535, 252, "1")])}
<div class="step"><span class="n">2</span><p>위쪽 탭에서 <b>선생님 계정</b>을 누릅니다. 학교 계정(총괄 선생님)에게만 보이는 탭이에요.</p></div>
{crop("u2_tab", "u1_tab.png", (0, 55, 540, 205), [(155, 118, 212, 143, "2")])}
""", 3))

pages.append(page("udj", f"""
<h2>② 계정 만들기 · 권한 주기</h2>
<div class="step"><span class="n">A</span><p><b>처음 쓰는 이메일</b> → <b>새 선생님 계정 만들기</b>: 이름·학교 이메일·담당을 넣고 <b>[계정 만들고 초대 메일 보내기]</b>. 선생님이 메일 링크에서 비밀번호를 정해요(7일 안, 한 번).</p></div>
{crop("u3_new", "u2_new_filled.png", (8, 215, 532, 352), [(22, 282, 518, 310, ""), (400, 314, 518, 341, "A")])}
<div class="step"><span class="n">B</span><p><b>이미 가입한 선생님</b>(우리동네 직업계고·기록해·준비해에서 쓰는 이메일) → <b>이미 가입한 선생님에게 권한 주기</b>: 이메일·담당을 넣고 <b>[선생님 권한 주기]</b>. 비밀번호는 쓰던 그대로예요.</p></div>
{crop("u4_grant", "u4_grant_filled.png", (8, 422, 532, 558), [(22, 489, 518, 517, ""), (440, 520, 518, 547, "B")])}
<p class="note">담당: <b>입학 담당</b>(학교 문의 답변) 또는 <b>○○과 담당</b>(자기 학과 문의·학과 정보·진학/취업 숫자).</p>
""", 4))

pages.append(page("udj", f"""
<h2>③ 목록에서 확인 · 관리</h2>
<div class="step"><span class="n">3</span><p>권한을 주면 위에 알림이 뜨고, 아래 <b>선생님 계정</b> 목록에 들어옵니다.</p></div>
{crop("u5_toast", "u5_grant_done.png", (137, 49, 408, 92), [])}
{crop("u5_list", "u5_grant_done.png", (8, 598, 532, 858), [(24, 771, 516, 808, "3"), (24, 810, 516, 846, "")])}
<ul class="pts">
<li>담당은 목록에서 바로 바꿀 수 있어요. 기록해에서 받은 선생님은 ‘학과 담당(학과 미정)’으로 들어오니 학과를 골라 주세요.</li>
<li><b>초대 메일 보냄</b> = 선생님이 아직 비밀번호를 정하지 않음 → [초대 메일 다시 보내기].</li>
<li>학교를 옮긴 선생님은 <b>[사용 중지]</b>. 계정 수가 다 차면 쓰지 않는 계정을 사용 중지하거나 플랜을 올려 주세요.</li>
</ul>""", 5))

# 기록해
pages.append(page("dy", f"""
<h2>① 가입한 선생님 찾아 권한 주기</h2>
<div class="step"><span class="n">1</span><p>학교 계정으로 로그인 → 위쪽 메뉴 <b>선생님 권한</b> → 첫 탭 <b>선생님 계정·권한 부여</b></p></div>
{crop("d1_menu", "d1_page.png", (0, 0, 540, 200), [(128, 35, 181, 58, "1"), (12, 172, 98, 194, "")])}
<div class="step"><span class="n">2</span><p>이메일·이름·연락처로 검색(2글자 이상) → <b>[선생님 권한 부여]</b>. 선생님이 먼저 우리동네 직업계고에 가입해 있어야 나와요.</p></div>
{crop("d2_search", "d2_search.png", (10, 205, 530, 358), [(26, 275, 480, 305, ""), (446, 315, 515, 339, "2")])}
""", 6))

pages.append(page("dy", f"""
<h2>② 담당 학급 넣고 마치기</h2>
<div class="step"><span class="n">3</span><p><b>담당 학급</b>(예: 1학년 2반, 담임 1개)을 넣고 <b>[권한 부여]</b>.</p></div>
{crop("d3_form", "d3_grant_form.png", (10, 372, 530, 498), [(26, 421, 185, 453, ""), (26, 459, 73, 482, "3")])}
<div class="step"><span class="n">4</span><p>‘우리 학교 선생님’ 목록에 들어오면 끝. 우리동네 직업계고 선생님 목록에도 함께 보여요.</p></div>
{crop("d4_done", "d4_granted.png", (10, 326, 530, 582), [(12, 328, 528, 358, ""), (24, 467, 528, 501, "4")])}
<p class="note"><b>학급 변경</b> 담임 학급 바꾸기 · <b>정지</b> 잠시 로그인 막기 · <b>권한 해제</b> 일반 회원으로(우리동네 직업계고 선생님 권한도 함께 빠짐)</p>
""", 7))

pages.append(page("dy", f"""
<h2>③ 엑셀로 담당 과목 한꺼번에</h2>
<div class="step"><span class="n">1</span><p>둘째 탭 <b>담당 과목·엑셀 등록</b> → <b>[양식 내려받기]</b>. 지금 선생님·과목이 채워져 있고 ‘과목 목록’ 시트가 함께 와요.</p></div>
{crop("d5_tab", "d5_excel_tab.png", (10, 168, 530, 306), [(100, 172, 181, 194, ""), (456, 218, 516, 239, "1")])}
<div class="step"><span class="n">2</span><p>엑셀에는 <b>선생님 이메일</b>과 <b>담당 과목</b> 두 칸만. 과목 여러 개는 쉼표(,)로, 이름은 ‘과목 목록’ 시트 그대로.</p></div>
<table class="xl"><tr><th></th><th>A 선생님 이메일</th><th>B 담당 과목</th></tr>
<tr><td>2</td><td>teacher.kim@example.com</td><td>프로그래밍, 데이터베이스</td></tr>
<tr><td>3</td><td>jung.saebom@example.com</td><td>문학, 수학Ⅰ</td></tr></table>
<div class="step"><span class="n">3</span><p><b>[파일 선택]</b>으로 올리면 먼저 <b>미리보기</b>(아직 바뀌지 않음) → 확인 뒤 <b>[○명 등록하기]</b>. 빨간 줄만 빠지고 나머지가 등록돼요.</p></div>
{crop("d6_preview", "d6_preview.png", (10, 278, 530, 522), [(26, 452, 514, 491, ""), (26, 497, 83, 519, "3")])}
""", 8))

# 준비해
pages.append(page("rh", f"""
<h2>① 선생님 추가하기</h2>
<div class="step"><span class="n">1</span><p>총괄 관리자로 로그인 → 왼쪽 메뉴 맨 위 <b>선생님 계정·권한</b> → <b>[선생님 추가]</b></p></div>
{crop("r1_menu", "r1_page.png", (0, 0, 540, 150), [(14, 72, 147, 98, "1"), (163, 110, 223, 136, "")])}
<div class="step"><span class="n">2</span><p>이름·이메일(필수, 로그인 아이디가 됨), 부서·직책, 연락처를 넣고 <b>볼 수 있는 학생</b>을 고른 뒤 <b>[계정 만들기]</b>.</p></div>
{crop("r3_form", "r3_form_filled.png", (163, 150, 527, 446), [(176, 334, 514, 361, ""), (176, 416, 235, 441, "2")])}
<p class="note"><b>볼 수 있는 학생</b>: 전체 학과, 또는 ‘○○과 학생만’(그 학과 학생의 시청 현황·작성 내용·3년 플랜·질문만 봐요).</p>
""", 9))

pages.append(page("rh", f"""
<h2>② 안내 메일과 관리</h2>
<div class="step"><span class="n">3</span><p>목록에 들어오고, 선생님 이메일로 안내 메일이 가요.</p></div>
{crop("r4_done", "r4_done.png", (163, 150, 527, 345), [(172, 263, 516, 302, "3")])}
<h3>안내 메일은 두 가지</h3>
<ul class="pts">
<li><b>처음 쓰는 이메일</b> → 새 계정 + 비밀번호 설정 링크(7일 안에).</li>
<li><b>이미 우리동네 직업계고·기록해에서 쓰는 이메일</b> → 권한만 더하고, 쓰던 비밀번호로 로그인 안내.</li>
</ul>
<h3>관리</h3>
<ul class="pts">
<li>목록의 <b>수정 · 안내 메일 다시 · 삭제</b>. 삭제하면 준비해 권한만 빠지고 계정은 남아요.</li>
<li>준비해 선생님은 기록해에도 선생님으로 따라 들어가요(따로 주지 않아도 돼요).</li>
<li>총괄 관리자는 학교마다 한 명. 담당자가 바뀌면 준비해 운영팀에 ‘총괄 지정’을 요청해 주세요.</li>
</ul>""", 10))

# 11 이럴 땐
pages.append(page("", """
<h2 class="big">이럴 땐 이렇게</h2>
<div class="qa"><b>선생님이 안내 메일을 못 받았어요</b><p>스팸함을 먼저 확인해 주세요. 준비해 [안내 메일 다시], 우리동네 직업계고 [초대 메일 다시 보내기]. 링크는 7일 동안만 쓸 수 있어요.</p></div>
<div class="qa"><b>기록해 검색·엑셀에서 ‘가입하지 않은 이메일’</b><p>선생님께 우리동네 직업계고 일반 회원가입을 먼저 부탁하고, 가입한 이메일과 같은지 확인해 주세요.</p></div>
<div class="qa"><b>엑셀에서 ‘과목이 여러 학과·학년에 있어요’</b><p>양식의 ‘과목 목록’ 시트에서 이름을 그대로 복사해 쓰세요. 예: 프로그래밍 (컴퓨터소프트웨어과 2학년)</p></div>
<div class="qa"><b>우리동네 직업계고에서 “이미 가입된 이메일”</b><p>같은 탭 아래 <b>이미 가입한 선생님에게 권한 주기</b>에 그 이메일을 넣으세요.</p></div>
<div class="qa"><b>선생님이 다른 학교로 옮겼어요</b><p>준비해 [삭제] · 기록해 [권한 해제] · 우리동네 직업계고 [사용 중지]. 계정은 남아 새 학교에서 다시 권한을 받을 수 있어요.</p></div>
<div class="qa"><b>학교 담당자(총괄)가 바뀌었어요</b><p>준비해는 운영팀에 ‘총괄 지정’ 요청. 우리동네 직업계고·기록해 학교 계정은 새 담당자에게 넘기고 비밀번호를 바꿔 주세요.</p></div>
<p class="contact">문의 070-7867-7970 · news@sinmoon.net</p>
""", 11))

CSS = (HERE / "style.css").read_text(encoding="utf-8")
doc = ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>선생님 계정·권한 화면 안내</title>'
       f'<style>{CSS}</style></head><body>{"".join(pages)}</body></html>')
(HERE / "grant_mobile.html").write_text(doc, encoding="utf-8")
print("pages", len(pages))
