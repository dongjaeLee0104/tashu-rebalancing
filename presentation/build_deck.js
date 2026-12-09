// 발표 자료 만들기: node build_deck.js → 타슈_선제재배치_발표.pptx
// 사진 자리는 회색 점선 상자로 비워 두고, 넣을 사진을 적어 둔다. 숫자 출처: docs/experiments.md
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.PPTX_SKILL + "/scripts/apply_theme.js");

const OUT = "타슈_선제재배치_발표.pptx";
const THEME = {
  name: "Tashu",
  headFontFace: "Malgun Gothic",
  bodyFontFace: "Malgun Gothic",
  colors: {
    dk1: "212529", lt1: "FFFFFF", dk2: "1B2A3A", lt2: "F1F3F5",
    accent1: "D9480F", accent2: "1971C2", accent3: "2B8A3E", accent4: "7048E8",
    accent5: "868E96", accent6: "F59F00", hlink: "1971C2", folHlink: "7048E8",
  },
};
const HEX = { gray: "ADB5BD", orange: "D9480F", blue: "74C0FC", grid: "E9ECEF", label: "495057" };

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "타슈 선제 재배치 추천";
const C = pres.SchemeColor;
const W = 13.333;
const CHART_FONT = "+mn-lt";

pres.defineSlideMaster({
  title: "DARK",
  background: { color: C.text2 },
  objects: [],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.4, w: 12.1, h: 0.85,
      fontSize: 32, bold: true, color: C.text1, valign: "middle", align: "left", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.3, y: 6.95, w: 0.6, h: 0.3, fontSize: 11, color: C.accent5, align: "right" },
});

// 사진 자리: 점선 상자 + 넣을 사진 설명
function photoSlot(slide, x, y, w, h, what, dark = false, label = "사진 자리") {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, rectRadius: 0.12, objectName: "사진 자리",
    fill: { color: dark ? "2A3B4D" : C.background2 },
    line: { color: dark ? "5C6B7A" : C.accent5, width: 1.25, dashType: "dash" },
  });
  slide.addText([
    { text: label, options: { bold: true, fontSize: 16, breakLine: true } },
    { text: what, options: { fontSize: 14 } },
  ], { x: x + 0.3, y, w: w - 0.6, h, align: "center", valign: "middle", isTextBox: true,
    color: dark ? "ADB5BD" : C.accent5, objectName: "사진 설명" });
}

function numCircle(slide, x, y, d, n, fill = C.accent1) {
  slide.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color: fill }, line: { color: fill } });
  slide.addText(String(n), { x, y, w: d, h: d, align: "center", valign: "middle", margin: 0,
    fontSize: Math.round(d * 26), bold: true, color: C.background1, isTextBox: true });
}

function card(slide, x, y, w, h, fill = C.background2) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12,
    fill: { color: fill }, line: { color: fill } });
}

// ---------- 1. 표지 ----------
{
  const s = pres.addSlide({ masterName: "DARK" });
  s.addText("2026 하반기 AI·SW창의융합 경진대회  ·  AI/빅데이터", { x: 0.7, y: 1.3, w: 6.4, h: 0.4,
    fontSize: 14, color: "FFA94D", margin: 0, isTextBox: true });
  s.addText("타슈 선제 재배치 추천", { x: 0.7, y: 1.85, w: 6.5, h: 1.2, fontSize: 44, bold: true,
    color: C.background1, margin: 0, isTextBox: true, fontFace: THEME.headFontFace });
  s.addText("자전거가 모자랄 곳을 미리 예측하고\n재배치 트럭 경로까지 추천합니다", { x: 0.7, y: 3.15, w: 6.4, h: 1.1,
    fontSize: 20, color: "CED4DA", margin: 0, isTextBox: true });
  s.addText("우송대학교 [학과] [이름]\n지도교수 왕중민", { x: 0.7, y: 5.4, w: 6.0, h: 0.9,
    fontSize: 16, color: "CED4DA", margin: 0, isTextBox: true });
  photoSlot(s, 7.1, 2.65, 5.6, 2.2, "트럭 경로가 그려진 실시간 지도 캡처\n(③ 트럭 추천 경로 탭, 지도 부분만)", true);
  s.addNotes("타슈 자전거가 모자랄 곳을 미리 예측하고, 재배치 트럭 경로까지 추천하는 서비스를 소개하겠습니다. (15초)");
}

// ---------- 2. 문제 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("빌리러 갔는데, 자전거가 없다", { placeholder: "title" });
  const rows = [
    ["자취방에서 대전역까지", "걷기엔 멀고 버스는 애매한 거리라 타슈를 탄다"],
    ["매주 비슷한 시간에 빈 대여소", "근처에 자전거가 한 대도 없는 날이 반복된다"],
    ["지금 재배치는 비고 나서 채운다", "출근 4시간 안에 이미 비어 버린다"],
  ];
  rows.forEach(([head, sub], i) => {
    const y = 1.75 + i * 1.5;
    numCircle(s, 0.6, y + 0.05, 0.55, i + 1);
    s.addText(head, { x: 1.4, y, w: 5.3, h: 0.5, fontSize: 20, bold: true, color: C.text1, margin: 0, isTextBox: true });
    s.addText(sub, { x: 1.4, y: y + 0.5, w: 5.3, h: 0.45, fontSize: 15, color: C.accent5, margin: 0, isTextBox: true });
  });
  card(s, 7.3, 1.6, 5.4, 4.7);
  s.addText("약 4만 건", { x: 7.6, y: 2.0, w: 4.8, h: 1.3, fontSize: 66, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("2026년 10월, 자전거가 없어 못 빌린 대여\n(이용 기록 분석 추정)", { x: 7.6, y: 3.35, w: 4.8, h: 0.8,
    fontSize: 15, color: C.text1, margin: 0, isTextBox: true });
  [["출근", "1.1만"], ["낮", "1.5만"], ["퇴근", "1.4만"]].forEach(([k, v], i) => {
    const x = 7.6 + i * 1.6;
    s.addText(v, { x, y: 4.6, w: 1.5, h: 0.6, fontSize: 24, bold: true, color: C.text1, margin: 0, isTextBox: true });
    s.addText(k, { x, y: 5.2, w: 1.5, h: 0.4, fontSize: 13, color: C.accent5, margin: 0, isTextBox: true });
  });
  s.addNotes("우송대 근처에서 자취하면서 본가에 갈 때마다 대전역까지 타슈를 탔는데, 근처 대여소에 자전거가 없는 날이 매주 비슷한 시간에 반복됐습니다. 만들면서 기록을 분석해 보니 10월 한 달에만 자전거가 없어 못 빌린 대여가 약 4만 건으로 추정됩니다. 지금 재배치는 빈 뒤에 채우는 방식이라 늦습니다. (40초)");
}

// ---------- 3. 해결 흐름 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("예측부터 트럭 경로까지, 한 화면에서", { placeholder: "title" });
  const steps = [
    ["예측", "대여소 약 1,400곳의 출근·낮·퇴근 대여와 반납"],
    ["모자랄 곳", "실시간 재고에 예측을 더해 비게 될 곳 표시"],
    ["트럭 대수", "1대씩 늘려 보며\n필요한 대수 추천"],
    ["경로", "실제 도로를 따라 싣고 내릴 순서"],
  ];
  const cw = 2.7, gap = 0.43;
  steps.forEach(([head, sub], i) => {
    const x = 0.6 + i * (cw + gap);
    card(s, x, 1.9, cw, 2.9);
    numCircle(s, x + 0.3, 2.2, 0.7, i + 1);
    s.addText(head, { x: x + 0.3, y: 3.1, w: cw - 0.6, h: 0.55, fontSize: 22, bold: true, color: C.text1, margin: 0, isTextBox: true });
    s.addText(sub, { x: x + 0.3, y: 3.7, w: cw - 0.6, h: 1.2, fontSize: 15, color: C.text1, margin: 0, valign: "top", isTextBox: true });
    if (i < 3) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + cw + 0.08, y: 3.35, w: 0.27, h: 0.4,
      fill: { color: C.accent5 }, line: { color: C.accent5 } });
  });
  s.addText("기술 구성", { x: 0.6, y: 5.0, w: 4, h: 0.35, fontSize: 14, bold: true, color: C.accent5, margin: 0, isTextBox: true });
  const tech = [
    ["데이터 수집", "GitHub Actions\n기상청 · 타슈 API"], ["예측", "LightGBM"], ["경로", "OSRM\nOpenStreetMap"],
    ["화면", "React"], ["서버", "FastAPI"], ["배포", "AWS EC2 · Docker"],
  ];
  const tw = 1.8, tg = 0.26;
  tech.forEach(([head, sub], i) => {
    const x = 0.6 + i * (tw + tg);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 5.4, w: tw, h: 1.2, rectRadius: 0.12, objectName: "기술 " + head,
      fill: { color: C.background2 }, line: { color: C.background2 } });
    s.addText([
      { text: head, options: { fontSize: 14, bold: true, color: C.accent1, breakLine: true } },
      { text: sub, options: { fontSize: 12, color: C.text1 } },
    ], { x, y: 5.4, w: tw, h: 1.2, align: "center", valign: "middle", margin: 4, isTextBox: true });
    if (i < 5) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + tw + 0.06, y: 5.88, w: 0.14, h: 0.24,
      fill: { color: C.accent5 }, line: { color: C.accent5 } });
  });
  s.addNotes("운영 담당자가 아침에 한 화면을 열면 네 가지가 한 번에 나옵니다. 어디가 모자랄지, 트럭이 몇 대 필요한지, 어떤 경로로 가면 되는지입니다. 웹으로 배포되어 지금 바로 쓸 수 있습니다. (35초)");
}

// ---------- 4. 데이터와 모델 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("공개 데이터로 직접 학습한 예측 모델", { placeholder: "title" });
  const data = [
    ["타슈 이용 기록", "2024.8~2026.10, 약 2,400만 건"],
    ["기상청 단기예보", "기온·강수·바람, 오늘과 내일"],
    ["타슈 실시간 재고", "10분마다 직접 수집"],
  ];
  data.forEach(([head, sub], i) => {
    const y = 1.6 + i * 1.4;
    card(s, 0.6, y, 3.7, 1.15);
    s.addText(head, { x: 0.85, y: y + 0.15, w: 3.3, h: 0.45, fontSize: 18, bold: true, color: C.text1, margin: 0, isTextBox: true });
    s.addText(sub, { x: 0.85, y: y + 0.6, w: 3.3, h: 0.4, fontSize: 14, color: C.accent5, margin: 0, isTextBox: true });
  });
  s.addShape(pres.shapes.RIGHT_ARROW, { x: 4.45, y: 3.05, w: 0.4, h: 0.5, fill: { color: C.accent5 }, line: { color: C.accent5 } });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 5.0, y: 2.2, w: 2.4, h: 2.2, rectRadius: 0.12,
    fill: { color: C.text2 }, line: { color: C.text2 } });
  s.addText([
    { text: "LightGBM", options: { fontSize: 22, bold: true, breakLine: true } },
    { text: "대여소 × 시간대\n대여·반납 예측", options: { fontSize: 14, color: "CED4DA" } },
  ], { x: 5.0, y: 2.2, w: 2.4, h: 2.2, align: "center", valign: "middle", color: C.background1, isTextBox: true });
  s.addShape(pres.shapes.RIGHT_ARROW, { x: 7.55, y: 3.05, w: 0.4, h: 0.5, fill: { color: C.accent5 }, line: { color: C.accent5 } });
  s.addChart(pres.charts.BAR, [{ name: "대여 예측 오차", labels: ["평균 방식", "우리 모델"], values: [3.04, 2.26] }], {
    x: 8.1, y: 1.5, w: 4.6, h: 3.9, barDir: "col", chartColors: [HEX.gray, HEX.orange],
    showTitle: true, title: "대여 예측 오차 (MAE, 대)", titleFontSize: 14, titleColor: HEX.label, titleFontFace: CHART_FONT,
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.00", dataLabelFontSize: 14, dataLabelColor: HEX.label,
    dataLabelFontFace: CHART_FONT, catAxisLabelFontSize: 14, catAxisLabelColor: HEX.label, catAxisLabelFontFace: CHART_FONT,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 3.6, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showLegend: false, barGapWidthPct: 60,
  });
  s.addText([
    { text: "오차 26% ↓", options: { bold: true, color: C.accent1 } },
    { text: "  (2026년 10월 시험)", options: { color: C.accent5 } },
  ], { x: 8.1, y: 5.45, w: 4.6, h: 0.45, fontSize: 18, align: "center", margin: 0, isTextBox: true });
  s.addText("실제 조건에 맞춰 학습: 공개 기록은 전전달 말까지, 날씨는 예보 · 학습 ~8월, 검증 9월, 시험 10월",
    { x: 0.6, y: 6.35, w: 11.5, h: 0.4, fontSize: 12, color: C.accent5, margin: 0, isTextBox: true });
  s.addNotes("타슈 공개 이용 기록 약 2,400만 건과 기상청 날씨로 LightGBM 모델을 학습했습니다. 대여소 약 1,400곳마다 출근, 낮, 퇴근에 몇 대를 빌려 가고 몇 대가 반납될지 예측합니다. 공개 기록은 한 달 늦게 올라오기 때문에 실제와 같은 조건으로 학습했고, 8월까지 학습, 9월 검증, 모델이 보지 않은 10월로 시험했습니다. 평균으로 예측하는 방식보다 오차가 26% 줄었습니다. (50초)");
}

// ---------- 5. 모자랄 곳과 트럭 대수 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("모자랄 곳을 고르고, 트럭 대수를 정한다", { placeholder: "title" });
  card(s, 0.6, 1.5, 6.4, 1.55);
  s.addText("빌려 갈 수 − 예상 재고 − 0.7 × 반납 ≥ 1대", { x: 0.9, y: 1.68, w: 5.9, h: 0.6,
    fontSize: 20, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("→ 모자랄 곳 (반납은 70%만 제때 온다고 봄, 10월 기록으로 정함)", { x: 0.9, y: 2.3, w: 5.9, h: 0.5,
    fontSize: 14, color: C.text1, margin: 0, isTextBox: true });
  const pts = [
    ["예상 재고", "지금 재고 + 시작 전까지 빠져나갈 자전거"],
    ["트럭 대수", "1대씩 늘려 보고, 더 살리는 양이 절반 아래면 멈춤"],
  ];
  pts.forEach(([head, sub], i) => {
    const y = 3.35 + i * 0.85;
    s.addText([
      { text: head + "  ", options: { bold: true, color: C.text1 } },
      { text: sub, options: { color: C.text1 } },
    ], { x: 0.6, y, w: 6.4, h: 0.6, fontSize: 16, margin: 0, isTextBox: true });
  });
  s.addText("트럭 26% ↓", { x: 0.6, y: 5.15, w: 6.4, h: 0.9, fontSize: 44, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("'항상 3대'와 같은 효과를 더 적은 트럭으로 (출근 시간대)", { x: 0.6, y: 6.05, w: 6.4, h: 0.4,
    fontSize: 14, color: C.accent5, margin: 0, isTextBox: true });
  photoSlot(s, 7.4, 2.85, 5.3, 2.25, "③ 트럭 추천 경로 탭의\n'트럭 몇 대' 그래프 캡처\n(추천 대수가 표시된 상태)");
  s.addNotes("지금 재고에 시간대 시작 전까지 빠져나갈 자전거를 더해 예상 재고를 구하고, 빌려 갈 수가 예상 재고와 제때 올 반납보다 1대 이상 많으면 모자랄 곳으로 봅니다. 반납은 70%만 제때 온다고 봤습니다. 트럭은 1대씩 늘려 보다가 더 살리는 양이 트럭 한 대 몫의 절반 아래로 떨어지면 멈춥니다. 그 결과 항상 3대를 보내는 것과 같은 효과를 트럭 26% 적게 냅니다. (45초)");
}

// ---------- 6. 경로 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("실제 도로 위 경로, 같은 곳 작업은 묶어서", { placeholder: "title" });
  photoSlot(s, 0.6, 1.45, 12.1, 4.2, "지도 번호를 눌러 트럭 하나만 진하게 한\n경로 지도 확대 캡처\n(동그라미·네모·점선이 보이게)");
  const ly = 5.95;
  // 싣는 곳: 흰 동그라미 / 내리는 곳: 색 네모 / 빈 차 이동: 점선
  s.addShape(pres.shapes.OVAL, { x: 0.6, y: ly, w: 0.45, h: 0.45, fill: { color: C.background1 }, line: { color: C.accent4, width: 2.5 } });
  s.addText("3", { x: 0.6, y: ly, w: 0.45, h: 0.45, align: "center", valign: "middle", margin: 0, fontSize: 13, bold: true, color: C.accent4, isTextBox: true });
  s.addText("싣는 곳", { x: 1.2, y: ly, w: 1.3, h: 0.45, fontSize: 16, color: C.text1, margin: 0, valign: "middle", isTextBox: true });
  s.addShape(pres.shapes.RECTANGLE, { x: 2.55, y: ly, w: 0.45, h: 0.45, fill: { color: C.accent4 }, line: { color: C.accent4 } });
  s.addText("3", { x: 2.55, y: ly, w: 0.45, h: 0.45, align: "center", valign: "middle", margin: 0, fontSize: 13, bold: true, color: C.background1, isTextBox: true });
  s.addText("내리는 곳 (같은 번호끼리 짝)", { x: 3.15, y: ly, w: 3.2, h: 0.45, fontSize: 16, color: C.text1, margin: 0, valign: "middle", isTextBox: true });
  s.addShape(pres.shapes.LINE, { x: 6.45, y: ly + 0.225, w: 0.45, h: 0, line: { color: C.accent4, width: 3, dashType: "dash" } });
  s.addText("빈 차로 이동", { x: 7.05, y: ly, w: 1.6, h: 0.45, fontSize: 16, color: C.text1, margin: 0, valign: "middle", isTextBox: true });
  s.addText("이동 거리 30% ↓", { x: 8.9, y: 5.75, w: 3.8, h: 0.6, fontSize: 30, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("정차 횟수 25% ↓ · 옮기는 자전거 수는 그대로", { x: 8.9, y: 6.35, w: 3.8, h: 0.35, fontSize: 12, color: C.text1, margin: 0, isTextBox: true });
  s.addText("OSRM 길찾기 (OpenStreetMap 대전 지도)", { x: 0.6, y: 6.55, w: 5.0, h: 0.3, fontSize: 11, color: C.accent5, margin: 0, isTextBox: true });
  s.addNotes("OSRM 길찾기로 실제 도로를 따라 경로와 운전 시간을 계산합니다. 동그라미는 싣는 곳, 네모는 내리는 곳이고 같은 번호끼리 짝입니다. 점선은 빈 차로 다음 싣는 곳에 가는 길입니다. 같은 곳에 내리는 작업은 한 트럭이 묶어서 처리해서, 옮기는 자전거 수는 그대로 두고 이동 거리를 30% 줄였습니다. (30초)");
}

// ---------- 7. 시연 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("시연", { placeholder: "title" });
  photoSlot(s, 0.6, 1.45, 12.1, 5.3, "시연 영상 (1분 15초, 시나리오 장면 2~5)\n시간대 고르기 → 모자랄 곳 → 트럭 추천 대수 → 경로 클릭\n삽입 > 비디오로 넣고, 소리는 끄고 직접 설명", false, "영상 자리");
  s.addNotes("영상에 맞춰 설명합니다. 시간대 고르기 → 모자랄 곳 1위 클릭 → 트럭 추천 경로 탭 → 지도 번호를 눌러 트럭 하나만 보기. 실시간 숫자는 그날마다 달라서 숫자 대신 화면을 가리키며 말하기. (1분 15초)");
}

// ---------- 8. 10월 재생 검증 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("모델이 안 본 10월을 다시 돌려 보니", { placeholder: "title" });
  s.addChart(pres.charts.BAR, [
    { name: "평균 방식", labels: ["출근", "낮", "퇴근"], values: [0.3, 0.4, 0.6] },
    { name: "이 작품 (AI)", labels: ["출근", "낮", "퇴근"], values: [4.6, 3.8, 3.7] },
    { name: "같은 트럭으로 가능한 최대", labels: ["출근", "낮", "퇴근"], values: [19.3, 15.3, 15.7] },
  ], {
    x: 0.6, y: 1.4, w: 8.0, h: 5.3, barDir: "col", barGrouping: "clustered", chartColors: [HEX.gray, HEX.orange, HEX.blue],
    showTitle: true, title: "못 빌린 대여 감소율 (트럭 2대, 2026년 10월 31일)", titleFontSize: 14, titleColor: HEX.label, titleFontFace: CHART_FONT,
    showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: '0.0"%"', dataLabelFontSize: 12, dataLabelColor: HEX.label,
    dataLabelFontFace: CHART_FONT, catAxisLabelFontSize: 14, catAxisLabelColor: HEX.label, catAxisLabelFontFace: CHART_FONT,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 22, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showLegend: true, legendPos: "b", legendFontSize: 12, legendColor: HEX.label, legendFontFace: CHART_FONT, barGapWidthPct: 70,
  });
  s.addText("6~15배", { x: 9.0, y: 1.8, w: 3.7, h: 1.2, fontSize: 60, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("같은 트럭으로 평균 방식보다\n못 빌린 대여를 더 줄임", { x: 9.0, y: 3.0, w: 3.7, h: 0.8, fontSize: 16, color: C.text1, margin: 0, isTextBox: true });
  s.addText("날마다 '그날 아침'처럼 계획하고\n실제 기록으로 못 빌린 대여를 셈\n\n미래를 다 알아도 최대 15~19%", {
    x: 9.0, y: 4.3, w: 3.7, h: 1.6, fontSize: 14, color: C.accent5, margin: 0, valign: "top", isTextBox: true });
  s.addNotes("정말 효과가 있는지 확인하려고, 모델이 보지 않은 10월 31일을 하루씩 그날 아침처럼 계획하고 실제 기록으로 못 빌린 대여를 세어 봤습니다. 트럭 2대로 평균 방식은 0.3~0.6%, 이 작품은 3.7~4.6%를 줄였습니다. 6~15배입니다. 미래를 다 알아도 같은 트럭으로는 최대 15~19%라서, 트럭이 옮길 수 있는 양이 한계입니다. (50초)");
}

// ---------- 9. 실제 재고 검증 ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("실제 재고로 다시 확인했다", { placeholder: "title" });
  card(s, 0.6, 1.55, 5.9, 3.4);
  s.addText("81%", { x: 0.95, y: 1.85, w: 5.2, h: 1.3, fontSize: 72, bold: true, color: C.accent1, margin: 0, isTextBox: true });
  s.addText("시작 1시간 전에 고른 모자랄 곳 중\n실제로 30분 이상 빈 곳", { x: 0.95, y: 3.3, w: 5.2, h: 0.9, fontSize: 17, color: C.text1, margin: 0, isTextBox: true });
  card(s, 6.8, 1.55, 5.9, 3.4);
  s.addText("23~28% ↓", { x: 7.15, y: 1.85, w: 5.2, h: 1.3, fontSize: 60, bold: true, color: C.accent2, margin: 0, isTextBox: true });
  s.addText("시간대 시작 재고 예상 오차\n(4~10시간 전, 많이 쓰는 100곳)", { x: 7.15, y: 3.3, w: 5.2, h: 0.9, fontSize: 17, color: C.text1, margin: 0, isTextBox: true });
  s.addText([
    { text: "검증 결과로 기준을 2대 → 1대로 조정  ", options: { bold: true, color: C.text1 } },
    { text: "평일 적중 77% → 83%, 놓친 대여 잡아낸 몫 21% → 42%", options: { color: C.text1 } },
  ], { x: 0.6, y: 5.35, w: 12.1, h: 0.5, fontSize: 17, margin: 0, isTextBox: true });
  s.addText("타슈 재고 10분 기록, 2026.12.4~12.8 (평일 포함)", { x: 0.6, y: 6.25, w: 12.1, h: 0.35, fontSize: 12, color: C.accent5, margin: 0, isTextBox: true });
  s.addNotes("실시간 서비스의 판단이 실제로 맞는지 타슈 재고 10분 기록으로 확인했습니다. 시작 1시간 전에 고른 모자랄 곳 중 81%가 실제로 30분 이상 비었고, 시간대 시작 재고 예상 오차는 지금 재고를 그대로 쓰는 것보다 23~28% 작았습니다. 이 결과를 보고 기준을 2대에서 1대로 낮췄더니 평일 적중률과 놓친 대여를 잡아내는 몫이 모두 올라갔습니다. (30초)");
}

// ---------- 10. 마무리 ----------
{
  const s = pres.addSlide({ masterName: "DARK" });
  s.addText("비고 나서가 아니라, 비기 전에", { x: 0.7, y: 0.8, w: 11.9, h: 1.0, fontSize: 40, bold: true,
    color: C.background1, margin: 0, isTextBox: true, fontFace: THEME.headFontFace });
  const items = [
    "아침 한 화면에서 모자랄 곳, 트럭 수, 경로를 결정",
    "새 이용 기록이 나올 때마다 재학습해 계속 정확하게",
    "대여 기록과 날씨만 있으면 다른 도시 공공자전거에도 적용",
  ];
  items.forEach((t, i) => {
    const y = 2.3 + i * 1.0;
    numCircle(s, 0.7, y, 0.55, i + 1);
    s.addText(t, { x: 1.5, y, w: 7.6, h: 0.55, fontSize: 20, color: C.background1, margin: 0, valign: "middle", isTextBox: true });
  });
  s.addText("다음 단계: 숨은 수요 보정 · 여러 곳 섞인 경로 묶기 · 차고지 왕복 반영", { x: 0.7, y: 5.45, w: 8.6, h: 0.4,
    fontSize: 14, color: "ADB5BD", margin: 0, isTextBox: true });
  s.addText("감사합니다", { x: 0.7, y: 6.2, w: 6.0, h: 0.6, fontSize: 24, bold: true, color: "FFA94D", margin: 0, isTextBox: true });
  photoSlot(s, 10.0, 4.2, 2.6, 2.6, "배포 주소\nQR 코드", true);
  s.addNotes("기대 효과는 세 가지입니다. 운영 담당자가 아침 한 화면에서 결정할 수 있고, 새 기록이 나올 때마다 재학습해 정확해지고, 다른 도시에도 같은 방식을 쓸 수 있습니다. 다음으로는 숨은 수요 보정과 경로 개선을 해 보려 합니다. 비고 나서가 아니라 비기 전에 채우는 타슈 선제 재배치 추천이었습니다. 감사합니다. (30초)");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("wrote", OUT);
})();
