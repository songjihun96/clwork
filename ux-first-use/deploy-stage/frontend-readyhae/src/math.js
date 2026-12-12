// 기초수학 문제 생성기 — 시제품(docs/readyhae/prototype.html)의 규칙을 그대로 옮겼다.
// 같은 계열 키 + 세트 번호면 언제 열어도 같은 100문제가 나오고, 앞 세트와 겹치는 문제는 뺀다.
// 문제는 [문제, 정답, 단위, 풀이] 모양이다. 새 계열을 늘리려면 MATH_GEN 에 유형 함수를 더한다.
/* eslint-disable */
function rng(seed) { return function () { seed = seed + 0x6D2B79F5 | 0; var t = Math.imul(seed ^ seed >>> 15, 1 | seed); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function pick(r, arr) { return arr[Math.floor(r() * arr.length)]; }
function rint(r, a, b) { return a + Math.floor(r() * (b - a + 1)); }
function num(x) { return String(Math.round(x * 100) / 100); }
// 풀이 문장을 만드는 도우미 (문제를 만드는 난수 순서는 바꾸지 않아서 세트 문제는 그대로다)
function binToDecWhy(n) {
  var bits = n.toString(2), parts = [];
  for (var i = 0; i < bits.length; i++) if (bits.charAt(bits.length - 1 - i) === "1") parts.unshift(String(Math.pow(2, i)));
  return "2진수의 자리값은 오른쪽부터 1, 2, 4, 8, 16, 32, 64, 128 …처럼 2배씩 커집니다.\n" + bits + "에서 1이 있는 자리의 값만 더합니다.\n" + parts.join(" + ") + " = " + n;
}
function decToBinWhy(n) {
  var lines = [], x = n;
  while (x > 0) { lines.push(x + " ÷ 2 = " + Math.floor(x / 2) + " … 나머지 " + (x % 2)); x = Math.floor(x / 2); }
  return "10진수를 2로 계속 나누고, 나머지를 맨 아래부터 위로 읽습니다.\n" + lines.join("\n") + "\n나머지를 아래에서부터 읽으면 " + n.toString(2);
}
function hexToDecWhy(n) {
  var hx = n.toString(16).toUpperCase(), d = function (c) { return parseInt(c, 16); };
  var head = "16진수는 0~9 다음에 A=10, B=11, C=12, D=13, E=14, F=15를 씁니다.\n";
  if (hx.length === 1) return head + hx + "는 10진수로 " + n + "입니다.";
  return head + "두 자리 16진수는 앞자리가 16의 자리, 뒷자리가 1의 자리입니다.\n" + hx.charAt(0) + "(" + d(hx.charAt(0)) + ") × 16 + " + hx.charAt(1) + "(" + d(hx.charAt(1)) + ") = " + d(hx.charAt(0)) * 16 + " + " + d(hx.charAt(1)) + " = " + n;
}
var MATH_GEN = {
  mech: [
    function (r) { var n = rint(r, 1, 40) / 2; return [n + " inch는 몇 mm일까요? (1 inch = 25.4 mm)", num(n * 25.4), "mm", "1 inch가 25.4 mm이므로 inch 수에 25.4를 곱합니다.\n" + n + " × 25.4 = " + num(n * 25.4) + " mm"]; },
    function (r) { var k = pick(r, [2, 5, 10]), L = rint(r, 2, 40) * 5; return ["축척 1:" + k + " 도면에서 " + L + " mm로 그려진 부분의 실제 길이는?", num(L * k), "mm", "축척 1:" + k + "는 도면의 1 mm가 실제로는 " + k + " mm라는 뜻입니다.\n그래서 도면 길이에 " + k + "를 곱합니다.\n" + L + " × " + k + " = " + num(L * k) + " mm"]; },
    function (r) { var d = rint(r, 1, 40) * 5; return ["지름 " + d + " mm인 원의 둘레는? (π = 3.14)", num(3.14 * d), "mm", "원의 둘레 = 지름 × π(3.14)입니다.\n" + d + " × 3.14 = " + num(3.14 * d) + " mm"]; },
    function (r) { var a, b, n; do { a = pick(r, [10, 12, 15, 20, 24, 30, 40]); b = pick(r, [20, 30, 40, 48, 60]); n = pick(r, [2, 3, 4, 5, 6, 8]); } while ((a * n) % b); return ["잇수 " + a + "개 기어가 " + n + "바퀴 돌면, 맞물린 잇수 " + b + "개 기어는 몇 바퀴 돌까요?", num(a * n / b), "바퀴", "맞물린 두 기어는 서로 지나가는 톱니 수가 같습니다.\n돌리는 기어가 지나간 톱니 수: " + a + " × " + n + " = " + a * n + "개\n상대 기어는 톱니 " + b + "개가 지나가면 한 바퀴이므로 " + a * n + " ÷ " + b + " = " + num(a * n / b) + "바퀴"]; },
    function (r) { var rpm = rint(r, 1, 60) * 60; return [rpm.toLocaleString("ko-KR") + " rpm(분당 회전수)은 1초에 몇 번 회전할까요?", num(rpm / 60), "회", "rpm은 1분(60초) 동안 도는 횟수입니다.\n1초 동안 도는 횟수는 60으로 나눕니다.\n" + rpm + " ÷ 60 = " + num(rpm / 60) + "회"]; },
    function (r) { var L = rint(r, 10, 99), t = pick(r, [0.05, 0.1, 0.2, 0.5]), up = r() < 0.5; return ["치수가 " + L + " ± " + t + " mm일 때 허용되는 가장 " + (up ? "큰" : "작은") + " 치수는?", num(up ? L + t : L - t), "mm", L + " ± " + t + "는 " + L + " mm에서 " + t + " mm만큼 크거나 작아도 합격이라는 뜻입니다.\n가장 " + (up ? "큰" : "작은") + " 치수: " + L + (up ? " + " : " − ") + t + " = " + num(up ? L + t : L - t) + " mm"]; }
  ],
  elec: [
    function (r) { var i = rint(r, 1, 12), R = rint(r, 2, 30); return ["전압 " + i * R + " V, 저항 " + R + " Ω인 회로에 흐르는 전류는?", num(i), "A", "옴의 법칙: 전압(V) = 전류(I) × 저항(R)\n전류를 구할 때는 전압을 저항으로 나눕니다. I = V ÷ R\n" + i * R + " ÷ " + R + " = " + num(i) + " A"]; },
    function (r) { var i = rint(r, 1, 12), R = rint(r, 2, 30); return ["저항 " + R + " Ω에 전류 " + i + " A가 흐를 때 걸리는 전압은?", num(i * R), "V", "옴의 법칙: 전압(V) = 전류(I) × 저항(R)\n" + i + " × " + R + " = " + num(i * R) + " V"]; },
    function (r) { var k = pick(r, [1, 1.5, 2.2, 3.3, 4.7, 5.6, 6.8, 10, 15, 22, 33, 47, 68, 100]); return [k + " kΩ은 몇 Ω일까요?", num(k * 1000), "Ω", "k(킬로)는 1,000배라는 뜻입니다. 1 kΩ = 1,000 Ω\n" + k + " × 1,000 = " + num(k * 1000) + " Ω"]; },
    function (r) { var v = pick(r, [5, 12, 24, 48, 110, 220]), i = pick(r, [0.5, 1, 1.5, 2, 3, 4, 5]); return [v + " V에서 " + i + " A가 흐르는 기기의 전력은?", num(v * i), "W", "전력(P) = 전압(V) × 전류(I)\n" + v + " × " + i + " = " + num(v * i) + " W"]; },
    function (r) { var m = rint(r, 1, 39) * 25; return [m + " mA는 몇 A일까요?", num(m / 1000), "A", "m(밀리)는 1,000분의 1이라는 뜻입니다. 1 A = 1,000 mA\nA로 바꿀 때는 1,000으로 나눕니다.\n" + m + " ÷ 1,000 = " + num(m / 1000) + " A"]; },
    function (r) { var a = rint(r, 1, 50), b = rint(r, 1, 50); return [a + " Ω과 " + b + " Ω 저항을 직렬로 연결한 합성저항은?", num(a + b), "Ω", "직렬 연결(한 줄로 이은 연결)은 저항값을 그대로 더합니다.\n" + a + " + " + b + " = " + num(a + b) + " Ω"]; },
    function (r) { var a = rint(r, 1, 50) * 2; return ["같은 " + a + " Ω 저항 두 개를 병렬로 연결한 합성저항은?", num(a / 2), "Ω", "병렬 합성저항 = (R1 × R2) ÷ (R1 + R2)\n같은 저항 두 개면 한 개 값의 절반이 됩니다.\n(" + a + " × " + a + ") ÷ (" + a + " + " + a + ") = " + a + " ÷ 2 = " + num(a / 2) + " Ω"]; }
  ],
  elcn: [
    function (r) { var k = rint(r, 1, 200); return [k + " kHz는 몇 Hz일까요?", num(k * 1000), "Hz", "k(킬로)는 1,000배라는 뜻입니다. 1 kHz = 1,000 Hz\n" + k + " × 1,000 = " + num(k * 1000) + " Hz"]; },
    function (r) { var n = rint(r, 3, 255); return ["2진수 " + n.toString(2) + "을(를) 10진수로 바꾸면?", String(n), "", binToDecWhy(n)]; },
    function (r) { var n = rint(r, 2, 255); return ["10진수 " + n + "을(를) 2진수로 바꾸면?", n.toString(2), "", decToBinWhy(n)]; },
    function (r) { var v = rint(r, 1, 24), i = pick(r, [0.01, 0.02, 0.05, 0.1]); return ["저항에 " + v + " V가 걸리고 " + i + " A가 흐를 때 저항값은?", num(v / i), "Ω", "옴의 법칙: 전압(V) = 전류(I) × 저항(R)\n저항을 구할 때는 전압을 전류로 나눕니다. R = V ÷ I\n" + v + " ÷ " + i + " = " + num(v / i) + " Ω"]; },
    function (r) { var t = pick(r, [0.001, 0.002, 0.004, 0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.5]); return ["한 번 반복에 " + t + "초 걸리는 신호의 주파수는?", num(1 / t), "Hz", "주파수는 1초 동안 몇 번 반복되는지입니다.\n주파수 = 1 ÷ 한 번 걸리는 시간(주기)\n1 ÷ " + t + " = " + num(1 / t) + " Hz"]; },
    function (r) { var m = rint(r, 1, 100); return [m + " MHz는 몇 kHz일까요?", num(m * 1000), "kHz", "M(메가)는 k(킬로)의 1,000배입니다. 1 MHz = 1,000 kHz\n" + m + " × 1,000 = " + num(m * 1000) + " kHz"]; }
  ],
  sw: [
    function (r) { var n = rint(r, 3, 255); return ["2진수 " + n.toString(2) + "을(를) 10진수로 바꾸면?", String(n), "", binToDecWhy(n)]; },
    function (r) { var n = rint(r, 2, 255); return ["10진수 " + n + "을(를) 2진수로 바꾸면?", n.toString(2), "", decToBinWhy(n)]; },
    function (r) { var k = rint(r, 2, 64); return ["1 KB가 1,024 B일 때 " + k + " KB는 몇 B일까요?", String(k * 1024), "B", "1 KB = 1,024 B이므로 KB 수에 1,024를 곱합니다.\n" + k + " × 1,024 = " + k * 1024 + " B"]; },
    function (r) { var b = rint(r, 1, 64) * 8; return [b + " bit는 몇 byte일까요?", String(b / 8), "byte", "8 bit가 모여 1 byte가 됩니다. 그래서 8로 나눕니다.\n" + b + " ÷ 8 = " + b / 8 + " byte"]; },
    function (r) { var a = rint(r, 20, 500), b = rint(r, 3, 15); return [a + "을(를) " + b + "(으)로 나눈 나머지는?", String(a % b), "", a + " ÷ " + b + "의 몫은 " + Math.floor(a / b) + "입니다.\n" + b + " × " + Math.floor(a / b) + " = " + b * Math.floor(a / b) + "\n나머지 = " + a + " − " + b * Math.floor(a / b) + " = " + a % b]; },
    function (r) { var n = rint(r, 10, 255); return ["16진수 " + n.toString(16).toUpperCase() + "을(를) 10진수로 바꾸면?", String(n), "", hexToDecWhy(n)]; }
  ]
  ,
  // ── 2026-11-12 추가 계열(초안) ──
  design: [
    function (r) { var k = pick(r, [50, 100, 200]), L = rint(r, 2, 60) / 2; return ["축척 1:" + k + " 평면도에서 " + L + " cm로 그린 벽의 실제 길이는 몇 m일까요?", num(L * k / 100), "m", "축척 1:" + k + "는 도면의 1 cm가 실제로 " + k + " cm라는 뜻입니다.\n실제 길이: " + L + " × " + k + " = " + num(L * k) + " cm\n100 cm = 1 m이므로 " + num(L * k) + " ÷ 100 = " + num(L * k / 100) + " m"]; },
    function (r) { var dpi = pick(r, [150, 300]), w = rint(r, 2, 24) / 2; return [dpi + "dpi로 인쇄할 때 가로 " + w + "인치 그림은 가로 몇 픽셀이 필요할까요?", num(dpi * w), "픽셀", "dpi는 1인치에 들어가는 점(픽셀)의 개수입니다.\n" + w + "인치 × " + dpi + " = " + num(dpi * w) + "픽셀"]; },
    function (r) { var a = pick(r, [2, 4, 5, 8, 10]), t = pick(r, [1.5, 2, 2.5, 3, 4]), b = rint(r, 2, 20); return ["가로 " + a + " cm, 세로 " + b + " cm인 그림을 비율 그대로 가로 " + num(a * t) + " cm로 키우면 세로는 몇 cm일까요?", num(b * t), "cm", "가로가 " + a + " cm에서 " + num(a * t) + " cm로 " + t + "배가 됐습니다.\n비율을 지키려면 세로도 " + t + "배: " + b + " × " + t + " = " + num(b * t) + " cm"]; },
    function (r) { var k = rint(r, 20, 140); return ["16:9 화면의 가로가 " + 16 * k + " px이면 세로는 몇 px일까요?", String(9 * k), "px", "16:9는 가로 16칸일 때 세로 9칸이라는 뜻입니다.\n한 칸 = " + 16 * k + " ÷ 16 = " + k + " px\n세로 = " + k + " × 9 = " + 9 * k + " px"]; },
    function (r) { var L = rint(r, 2, 40) * 5, p = pick(r, [10, 20, 25, 40, 50, 75]); return ["원단 " + L + " m 가운데 " + p + "%를 썼어요. 쓴 원단은 몇 m일까요?", num(L * p / 100), "m", p + "%는 100으로 나눈 " + num(p / 100) + "입니다.\n" + L + " × " + num(p / 100) + " = " + num(L * p / 100) + " m"]; }
  ],
  civil: [
    function (r) { var s = pick(r, [1000, 2500, 5000, 25000]), d = rint(r, 1, 40) / 2; return ["축척 1:" + s.toLocaleString("ko-KR") + " 지도에서 " + d + " cm는 실제 몇 m일까요?", num(d * s / 100), "m", "지도의 1 cm가 실제로 " + s.toLocaleString("ko-KR") + " cm입니다.\n" + d + " × " + s + " = " + num(d * s) + " cm\n100 cm = 1 m이므로 ÷ 100 → " + num(d * s / 100) + " m"]; },
    function (r) { var H = pick(r, [20, 25, 40, 50, 100, 200]), p = rint(r, 1, 15); return ["수평거리 " + H + " m를 가는 동안 높이가 " + num(H * p / 100) + " m 올라가는 도로의 경사는 몇 %일까요?", String(p), "%", "경사(%) = 높이 차 ÷ 수평거리 × 100\n" + num(H * p / 100) + " ÷ " + H + " × 100 = " + p + "%"]; },
    function (r) { var x = rint(r, 1, 90) * 500; return [x.toLocaleString("ko-KR") + " m²는 몇 ha일까요? (1 ha = 10,000 m²)", num(x / 10000), "ha", "1 ha가 10,000 m²이므로 10,000으로 나눕니다.\n" + x + " ÷ 10,000 = " + num(x / 10000) + " ha"]; },
    function (r) { var a = rint(r, 2, 20), b = rint(r, 2, 20), t = pick(r, [0.1, 0.15, 0.2, 0.25, 0.3]); return ["가로 " + a + " m, 세로 " + b + " m, 두께 " + t + " m인 바닥을 만드는 데 필요한 콘크리트는 몇 m³일까요?", num(a * b * t), "m³", "부피 = 가로 × 세로 × 두께\n" + a + " × " + b + " × " + t + " = " + num(a * b * t) + " m³"]; },
    function (r) { var a = rint(r, 5, 80), b = rint(r, 5, 80); return ["가로 " + a + " m, 세로 " + b + " m인 땅의 넓이는 몇 m²일까요?", String(a * b), "m²", "직사각형 넓이 = 가로 × 세로\n" + a + " × " + b + " = " + a * b + " m²"]; }
  ],
  chem: [
    function (r) { var T = pick(r, [50, 100, 200, 250, 400, 500]), p = rint(r, 1, 30), s = T * p / 100; return ["물 " + num(T - s) + " g에 소금 " + num(s) + " g을 녹였어요. 소금물의 농도는 몇 %일까요?", String(p), "%", "농도(%) = 녹은 물질 ÷ 용액 전체 × 100\n용액 전체 = " + num(T - s) + " + " + num(s) + " = " + T + " g\n" + num(s) + " ÷ " + T + " × 100 = " + p + "%"]; },
    function (r) { var c1 = pick(r, [20, 40, 60]), f = pick(r, [2, 4, 5]), v = rint(r, 1, 20) * 10; return [c1 + "% 용액 " + v + " mL에 물을 더해 " + num(c1 / f) + "%로 만들면 전체는 몇 mL가 될까요?", String(v * f), "mL", "녹아 있는 물질의 양은 그대로이고 농도만 " + f + "분의 1로 줄었습니다.\n그래서 전체 양은 " + f + "배가 됩니다.\n" + v + " × " + f + " = " + v * f + " mL"]; },
    function (r) { var c = rint(r, -50, 150); return ["섭씨 " + c + " ℃는 절대온도로 몇 K일까요? (0 ℃ = 273 K)", String(c + 273), "K", "절대온도 = 섭씨온도 + 273\n" + c + " + 273 = " + (c + 273) + " K"]; },
    function (r) { var v = rint(r, 1, 99) * 50; return [v.toLocaleString("ko-KR") + " mL는 몇 L일까요?", num(v / 1000), "L", "1 L = 1,000 mL이므로 1,000으로 나눕니다.\n" + v + " ÷ 1,000 = " + num(v / 1000) + " L"]; },
    function (r) { var d = pick(r, [0.8, 0.9, 1.2, 1.5, 1.8]), v = rint(r, 1, 50) * 10; return ["밀도가 " + d + " g/mL인 액체 " + v + " mL의 질량은 몇 g일까요?", num(d * v), "g", "질량 = 밀도 × 부피\n" + d + " × " + v + " = " + num(d * v) + " g"]; }
  ],
  food: [
    function (r) { var g = rint(r, 2, 30) * 50, k = pick(r, [1.5, 2, 3, 4]); return ["4인분 레시피에 밀가루가 " + g + " g 들어가요. " + num(4 * k) + "인분을 만들려면 밀가루는 몇 g이 필요할까요?", num(g * k), "g", num(4 * k) + "인분은 4인분의 " + k + "배입니다.\n" + g + " × " + k + " = " + num(g * k) + " g"]; },
    function (r) { var F = rint(r, 2, 20) * 100, p = pick(r, [55, 60, 62, 65, 68, 70]); return ["밀가루 " + F.toLocaleString("ko-KR") + " g, 물 " + p + "%(베이커스 퍼센트)인 반죽에 물은 몇 g 넣을까요?", num(F * p / 100), "g", "베이커스 퍼센트는 밀가루를 100으로 본 비율입니다.\n" + F + " × " + p + " ÷ 100 = " + num(F * p / 100) + " g"]; },
    function (r) { var p = pick(r, [2000, 2500, 3000, 4000, 4500, 5000, 6000]), q = pick(r, [20, 25, 30, 35, 40]); return ["판매가 " + p.toLocaleString("ko-KR") + "원인 빵의 재료비가 " + (p * q / 100).toLocaleString("ko-KR") + "원이면 원가율은 몇 %일까요?", String(q), "%", "원가율 = 재료비 ÷ 판매가 × 100\n" + p * q / 100 + " ÷ " + p + " × 100 = " + q + "%"]; },
    function (r) { var t = pick(r, [12, 15, 18, 20, 25]), n = rint(r, 1, 10) * 2; return ["오븐에 한 번에 2판씩 들어가고 한 번 굽는 데 " + t + "분 걸려요. " + n + "판을 모두 구우려면 몇 분이 걸릴까요?", String(n / 2 * t), "분", n + "판 ÷ 2판 = " + n / 2 + "번 굽습니다.\n" + n / 2 + " × " + t + " = " + n / 2 * t + "분"]; },
    function (r) { var x = rint(r, 1, 60) / 4; return [x + " kg은 몇 g일까요?", num(x * 1000), "g", "1 kg = 1,000 g이므로 1,000을 곱합니다.\n" + x + " × 1,000 = " + num(x * 1000) + " g"]; }
  ],
  biz: [
    function (r) { var x = rint(r, 1, 300) * 1000; return ["공급가액 " + x.toLocaleString("ko-KR") + "원의 부가가치세(10%)는 몇 원일까요?", String(x / 10), "원", "부가가치세는 공급가액의 10%입니다.\n" + x + " × 0.1 = " + x / 10 + "원"]; },
    function (r) { var p = rint(r, 2, 100) * 1000, d = pick(r, [5, 10, 15, 20, 25, 30, 40, 50]); return ["정가 " + p.toLocaleString("ko-KR") + "원인 상품을 " + d + "% 할인하면 판매가는 몇 원일까요?", String(p * (100 - d) / 100), "원", d + "% 할인하면 정가의 " + (100 - d) + "%를 받습니다.\n" + p + " × " + (100 - d) + " ÷ 100 = " + p * (100 - d) / 100 + "원"]; },
    function (r) { var c = rint(r, 1, 50) * 1000, m = pick(r, [10, 20, 25, 30, 40, 50]); return ["원가 " + c.toLocaleString("ko-KR") + "원인 상품에 원가의 " + m + "%만큼 이익을 붙이면 판매가는 몇 원일까요?", String(c * (100 + m) / 100), "원", "판매가 = 원가 + 원가 × " + m + "%\n" + c + " + " + c * m / 100 + " = " + c * (100 + m) / 100 + "원"]; },
    function (r) { var P = rint(r, 1, 50) * 100000, q = pick(r, [2, 3, 4, 5]), n = rint(r, 1, 5); return ["원금 " + P.toLocaleString("ko-KR") + "원을 연 " + q + "% 단리로 " + n + "년 맡기면 이자는 몇 원일까요?", String(P * q * n / 100), "원", "단리 이자 = 원금 × 이율 × 기간\n" + P + " × " + q + "% × " + n + "년 = " + P * q * n / 100 + "원"]; },
    function (r) { var d = rint(r, 2, 30), days = rint(r, 2, 30); return ["재고 " + d * days + "개를 하루에 " + d + "개씩 팔면 며칠 만에 다 팔릴까요?", String(days), "일", d * days + " ÷ " + d + " = " + days + "일"]; }
  ]
};

export const MATH_TOTAL = 100;
const cache = {};
export function hasMath(key) { return !!MATH_GEN[key]; }
export function mathSet(key, set) {
  const ck = key + ":" + set;
  if (cache[ck]) return cache[ck];
  const gens = MATH_GEN[key], seen = {}, out = [];
  if (!gens) return (cache[ck] = []);
  for (let s = 1; s < set; s++) mathSet(key, s).forEach(function (q) { seen[q[0]] = 1; });
  const r = rng(set * 7919 + key.charCodeAt(0) * 104729 + key.length);
  for (let c = 0; out.length < MATH_TOTAL && c < 20000; c++) {
    const q = gens[c % gens.length](r);
    if (seen[q[0]]) continue;
    seen[q[0]] = 1; out.push(q);
  }
  while (out.length < MATH_TOTAL) out.push(gens[out.length % gens.length](r));
  return (cache[ck] = out);
}
// 답 비교(시제품과 같은 규칙): 공백·쉼표를 빼고 대문자로 맞춘 뒤 글자가 같거나, 숫자로 같으면 정답
export function sameAnswer(input, answer) {
  const v = String(input || "").replace(/[,\s]/g, "").toUpperCase();
  return v === String(answer) || (/^-?[0-9.]+$/.test(v) && Number(v) === Number(answer));
}
