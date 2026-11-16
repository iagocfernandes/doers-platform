// Original Doers office: neutral architecture and furniture; natural plants retain their color.
// All positions are in scene pixels; geometry never indicates real activity.
export const OFFICE_WIDTH = 1600;
export const OFFICE_HEIGHT = 1000;

// Profile order: Steve, comercial, diagnostic, marketing, frontoffice,
// ops, organizer, product, pm, visual. y is the avatar's feet; labels sit below it.
export const OFFICE_SLOTS = [
  { x: 240, y: 315 }, { x: 510, y: 345 }, { x: 750, y: 345 },
  { x: 990, y: 345 }, { x: 220, y: 590 }, { x: 510, y: 610 },
  { x: 750, y: 610 }, { x: 990, y: 610 }, { x: 620, y: 855 },
  { x: 990, y: 855 },
];

// Seats follow the open floor around the meeting table (1223–1420 × 210–301).
// Steve facilitates from the left seat; four participants use the pairs above/below.
export const OFFICE_MEETING_SEATS = [
  {x:1268,y:195}, {x:1390,y:195}, {x:1268,y:350},
  {x:1390,y:350}, {x:1193,y:280},
];

export const OFFICE_ZONES = [
  { id: 'meeting', label: 'Sala de reunião', x: 1165, y: 90, width: 350, height: 310, action: 'meeting' },
  { id: 'activities', label: 'Quadro de atividades', x: 500, y: 90, width: 540, height: 80, action: 'work', resource: true },
  { id: 'library', label: 'Biblioteca · Processos', x: 1224, y: 466, width: 280, height: 96, action: 'processes', resource: true },
  { id: 'lounge', label: 'Lounge da equipe', x: 70, y: 700, width: 365, height: 225, action: 'team' },
];

const C = {
  wall: '#52514e', wallLight: '#999793', cream: '#f8f7f3', creamDeep: '#ebe7de',
  floor: '#e7ded1', wood: '#d3bfaa', woodLight: '#eee2d1', woodDark: '#927f68',
  seat: '#51504d', sage: '#9c9b97', sageLight: '#b8b7b4', ink: '#3d3c3a',
  terracotta: '#ba795a', paper: '#faf9f6', shadow: '#43423f', glass: '#cacac8',
};
const r = (x, y, w, h, color, extra = '') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${color}" ${extra}/>`;
const path = (d, color, width = 2, extra = '') => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" ${extra}/>`;
const text = (x, y, value, size = 17, color = C.ink, extra = '') => `<text x="${x}" y="${y}" fill="${color}" font-size="${size}" font-family="Manrope,Arial,sans-serif" font-weight="600" ${extra}>${value}</text>`;
const shadow = (x, y, w, h) => r(x + 6, y + 10, w, h, C.shadow, 'opacity=".11"');

function plant(x, y, s = 1, pot = C.terracotta) {
  return `<g transform="translate(${x} ${y}) scale(${s})">${r(4, 43, 47, 10, C.shadow, 'opacity=".12"')}${r(13, 31, 27, 20, pot)}${r(9, 28, 35, 7, '#d5a27a')}${r(14, 28, 25, 4, '#796448')}${r(24, 8, 5, 24, '#527747')}${r(7, 12, 17, 12, '#5e8653')}${r(2, 7, 15, 10, '#739b65')}${r(15, 1, 15, 18, '#89a973')}${r(30, 5, 17, 12, '#456b48')}${r(35, 14, 17, 10, '#6c935b')}${r(24, 18, 18, 9, '#789b63')}</g>`;
}
function chair(x, y, tone = C.seat, rotation = 0) {
  return `<g transform="translate(${x} ${y}) rotate(${rotation})">${shadow(-22, -22, 44, 42)}${r(-18, 19, 5, 7, C.wall)}${r(13, 19, 5, 7, C.wall)}${r(-23, -23, 46, 12, tone)}${r(-25, -12, 8, 31, tone)}${r(17, -12, 8, 31, tone)}${r(-17, -13, 34, 31, C.sage)}${r(-13, -9, 26, 22, C.sageLight)}${r(-17, 15, 34, 6, tone)}</g>`;
}
function screen(x, y, accent = '#9b9995', wide = false) {
  const w = wide ? 69 : 55;
  return `${r(x + w / 2 - 3, y + 34, 6, 9, '#5d5c58')}${r(x + w / 2 - 13, y + 42, 26, 4, '#797874')}${r(x, y, w, 36, '#3f3e3c')}${r(x + 4, y + 4, w - 8, 26, accent)}${r(x + 8, y + 8, w - 20, 3, '#d8d7d5')}${r(x + 8, y + 15, w - 28, 3, '#c1c0be')}${r(x + 8, y + 22, w - 17, 3, '#c1c0be')}`;
}
function mug(x, y, color = C.paper) {
  return `${r(x + 12, y + 3, 5, 9, color)}${r(x, y, 13, 15, color)}${r(x + 3, y + 2, 7, 4, '#795c43')}${r(x + 2, y + 12, 9, 2, '#d4c5a5')}`;
}
function desk(cx, feet, variant, accent = '#9b9995') {
  const x = cx - 78, y = feet - 150;
  let objects = '';
  if (variant === 'visual') {
    objects = `${screen(22, 8, '#b5a58b', true)}${r(104, 13, 31, 23, '#f7e8cb')}${r(109, 17, 9, 8, '#bf8064')}${r(120, 17, 10, 8, '#9c9a96')}${r(109, 27, 21, 4, '#d2b587')}${r(103, 47, 27, 4, '#706f6b')}`;
  } else if (variant === 'product') {
    objects = `${screen(23, 8, accent)}${r(94, 12, 30, 22, '#666562')}${r(98, 16, 22, 13, '#cacac8')}${r(106, 36, 6, 5, '#5b5a57')}${r(98, 42, 23, 3, '#878580')}${r(132, 38, 11, 16, '#5b5a57')}`;
  } else if (variant === 'organizer' || variant === 'pm') {
    objects = `${screen(38, 7, accent)}${r(12, 15, 18, 27, '#f7e9c9')}${r(15, 20, 11, 3, '#b78056')}${r(15, 27, 11, 2, '#a5a4a0')}${r(15, 33, 8, 2, '#a5a4a0')}${r(107, 13, 26, 29, '#cfb17d')}${r(111, 10, 26, 28, '#f5e7c7')}${r(116, 15, 16, 3, '#999894')}${r(116, 22, 13, 3, '#b8b7b4')}${r(116, 29, 16, 3, '#b8b7b4')}`;
  } else if (variant === 'diagnostic') {
    objects = `${screen(28, 8, accent, true)}${r(110, 14, 25, 28, '#f5ecd6')}${r(114, 18, 5, 17, '#86847f')}${r(122, 24, 5, 11, '#c5a06b')}${r(130, 20, 3, 15, '#a5a4a1')}`;
  } else {
    objects = `${screen(40, 8, accent)}${r(12, 19, 20, 24, '#f2e5c7')}${r(16, 24, 13, 3, '#a1a09d')}${r(16, 31, 9, 2, '#b6b5b2')}${mug(118, 16)}`;
  }
  return `<g transform="translate(${x} ${y})">${shadow(0, 0, 156, 78)}${r(8, 69, 8, 15, C.woodDark)}${r(140, 69, 8, 15, C.woodDark)}${r(0, 0, 156, 75, C.woodDark)}${r(0, 0, 156, 66, C.wood)}${r(5, 5, 146, 55, C.woodLight)}${path('M6 61H150', '#bc9363', 3)}${objects}${r(56, 50, 46, 10, '#b9b8b5')}${path('M60 53H98M60 57H98', '#9c9a96', 1)}${r(107, 51, 8, 10, '#878681')}</g>${chair(cx, feet - 36, variant === 'steve' ? '#5e5d59' : '#716f6b')}`;
}
function rug(x, y, w, h, tone = '#bab9b6') {
  return `${r(x, y, w, h, tone)}${r(x + 8, y + 8, w - 16, h - 16, '#cac9c7', 'opacity=".65"')}${path(`M${x + 13} ${y + 17}H${x + w - 13}M${x + 13} ${y + h - 17}H${x + w - 13}`, '#9d9b97', 3)}${Array.from({ length: Math.floor(w / 16) }, (_, i) => path(`M${x + 8 + i * 16} ${y - 3}v6M${x + 8 + i * 16} ${y + h - 3}v6`, tone, 3)).join('')}`;
}
function shelf(x, y, w = 135) {
  const books = Array.from({ length: Math.floor((w - 14) / 13) }, (_, i) => r(8 + i * 13, 5 + i % 3 * 3, 9, 21 - i % 3 * 3, ['#706e6a', '#bb7e5d', '#e1c691', '#999793'][i % 4])).join('');
  return `<g transform="translate(${x} ${y})">${shadow(0, 0, w, 44)}${r(0, 0, w, 40, C.woodDark)}${r(5, 1, w - 10, 28, '#b28c60')}${books}${r(0, 29, w, 8, C.woodLight)}${r(7, 38, 6, 10, C.woodDark)}${r(w - 13, 38, 6, 10, C.woodDark)}</g>`;
}
function wall(x, y, w, h) {
  return `${r(x + 7, y + 10, w, h, C.shadow, 'opacity=".12"')}${r(x, y, w, h, C.wall)}${r(x, y, w, Math.min(7, h), '#999793')}`;
}
function windowPanel(x, y, w) {
  return `${r(x, y, w, 23, '#41403d')}${r(x + 5, y + 3, w - 10, 13, '#bbbab7')}${r(x + 10, y + 5, w - 20, 4, '#dad9d8')}${r(x + w / 2 - 3, y, 6, 20, '#605f5c')}${r(x - 4, y + 20, w + 8, 8, '#c6c5c3')}`;
}

export function renderOfficeScene() {
  const planks = Array.from({ length: 26 }, (_, i) => {
    const y = 83 + i * 32;
    return `${path(`M52 ${y}H1548`, '#b99467', 1, 'opacity=".25"')}${path(`M${85 + i % 4 * 127} ${y}v32M${650 + i % 3 * 113} ${y}v32M${1220 + i % 2 * 119} ${y}v32`, '#b99467', 1, 'opacity=".24"')}`;
  }).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${OFFICE_WIDTH} ${OFFICE_HEIGHT}" width="${OFFICE_WIDTH}" height="${OFFICE_HEIGHT}" aria-hidden="true" shape-rendering="crispEdges" class="office-scene-svg">
  <defs><pattern id="doers-kitchen-tile" width="36" height="36" patternUnits="userSpaceOnUse"><rect width="36" height="36" fill="#d4d3d1"/><path d="M0 0H36V36" stroke="#bdbcb9" fill="none" stroke-width="2"/></pattern></defs>
  ${r(0, 0, 1600, 1000, '#d5d5d3')}${r(16, 16, 1568, 968, '#c0bfbd')}
  ${r(28, 40, 1545, 925, C.shadow, 'opacity=".13"')}${r(40, 40, 1520, 910, C.floor)}${planks}
  <!-- Broad window light falls across clear floor, not over the furniture. -->
  <path d="M440 68H560L470 390H350ZM810 68H940L850 390H720ZM1220 68H1380L1280 382H1120Z" fill="#f5e9c4" opacity=".25"/>
  ${wall(36, 36, 1528, 23)}${wall(36, 36, 18, 914)}${wall(1546, 36, 18, 914)}${wall(36, 934, 465, 18)}${wall(590, 934, 974, 18)}
  ${r(54, 59, 1492, 8, '#acaba7')}${r(54, 924, 447, 10, '#b39167')}${r(590, 924, 956, 10, '#b39167')}
  ${windowPanel(105, 36, 215)}${windowPanel(440, 36, 220)}${windowPanel(795, 36, 220)}${windowPanel(1210, 36, 220)}
  <!-- Entrance, an open threshold and inset Doers mat. -->
  ${r(500, 934, 90, 18, '#a8a7a4')}${r(510, 952, 70, 11, '#95938f')}${r(504, 905, 80, 23, '#797773')}${text(544, 922, 'DOERS', 12, '#f2ead6', 'text-anchor="middle" letter-spacing="2"')}
  <!-- Steve's quiet corner: partial glass leaves a real, wide doorway. -->
  ${r(72, 90, 328, 289, '#ddd1ad', 'opacity=".62"')}${rug(145, 150, 190, 213, '#b4b3b0')}
  ${wall(395, 86, 9, 184)}${r(398, 95, 4, 165, '#cccbc9')}${path('M395 180H404', '#81807b', 4)}
  ${wall(77, 374, 90, 9)}${wall(327, 374, 77, 9)}${r(80, 88, 225, 26, '#565552')}${text(94, 107, 'CANTO DO STEVE', 14, C.paper)}
  ${shelf(89, 122, 115)}${plant(325, 117, .9)}${desk(240, 315, 'steve', '#94938f')}
  ${r(86, 238, 42, 83, '#8e8c88')}${r(91, 244, 32, 68, '#b1b0ac')}${r(96, 251, 23, 24, '#e0d5aa')}${r(96, 283, 23, 23, '#d5bf8c')}
  <!-- Studio task wall: columns and notes are objects, never fabricated live metrics. -->
  ${r(475, 82, 586, 91, C.shadow, 'opacity=".09"')}${r(470, 77, 586, 87, '#805f40')}${r(477, 84, 572, 73, '#e3dbc0')}
  ${text(492, 105, 'QUADRO DE ATIVIDADES', 15)}${r(492, 116, 165, 4, '#9c9b97')}${r(673, 116, 165, 4, '#bd986b')}${r(854, 116, 174, 4, '#7d7c77')}
  ${[504, 545, 586, 685, 726, 767, 866, 907, 948, 989].map((x, i) => `${r(x, 129, 26, 17, ['#d2b479', '#b1b0ae', '#c89375'][i % 3])}${r(x + 4, 133, 15, 2, '#f7e9c7', 'opacity=".8"')}`).join('')}
  <!-- Three distinct desk pods with generous cross-office circulation. -->
  ${rug(420, 184, 420, 197, '#c1c0be')}${rug(900, 184, 180, 197, '#b7b6b3')}
  ${shadow(584, 195, 88, 74)}${r(584, 195, 88, 74, C.woodDark)}${r(584, 195, 88, 65, C.wood)}${r(584, 200, 88, 55, C.woodLight)}${r(610, 211, 29, 26, '#e8d7b0')}${r(615, 216, 18, 3, '#94928e')}
  ${desk(510, 345, 'comercial')}${desk(750, 345, 'diagnostic', '#9f9e9a')}${desk(990, 345, 'marketing', '#b5af87')}
  ${plant(603, 255, .7)}${plant(1085, 221, .85)}
  ${r(1055, 280, 53, 38, '#b49a6d')}${r(1060, 285, 43, 27, '#f0e4c2')}${r(1065, 290, 11, 16, '#b98567')}${r(1080, 290, 17, 7, '#908e8a')}${r(1080, 301, 17, 5, '#ceb27e')}
  <!-- Glass meeting room with a working table, chairs, screen, and doorway. -->
  ${r(1165, 77, 363, 321, '#cfcecc')}${rug(1190, 160, 312, 214, '#b7b6b4')}
  ${wall(1155, 77, 10, 321)}${r(1158, 90, 4, 292, '#c8c7c5')}${path('M1155 190H1165M1155 300H1165', '#85837e', 4)}
  ${wall(1155, 395, 88, 10)}${wall(1355, 395, 173, 10)}${r(1177, 88, 211, 28, '#575653')}${text(1190, 108, 'SALA DE REUNIÃO', 17, C.paper)}
  ${r(1255, 129, 150, 15, '#41403e')}${r(1260, 132, 140, 7, '#aaa9a6')}
  ${chair(1268, 191, '#6d6b67', 180)}${chair(1372, 191, '#6d6b67', 180)}${chair(1268, 332, '#6d6b67')}${chair(1372, 332, '#6d6b67')}${chair(1205, 261, '#6d6b67', 90)}${chair(1434, 261, '#6d6b67', -90)}
  ${shadow(1223, 220, 197, 85)}${r(1223, 216, 197, 85, '#947045')}${r(1223, 210, 197, 78, C.wood)}${r(1229, 216, 185, 66, '#e5c18b')}${path('M1236 277H1407', '#c69e68', 3)}
  ${r(1294, 233, 45, 29, '#faf0d8')}${r(1301, 239, 27, 3, '#9d9b97')}${r(1301, 246, 31, 3, '#b7b6b4')}${mug(1250, 241)}${mug(1379, 242)}${plant(1471, 98, .8)}${plant(1468, 330, .72)}
  <!-- Main passage: restrained wayfinding is placed in the clear corridor. -->
  ${text(465, 423, 'ESTÚDIO', 16, '#756d4e', 'letter-spacing="3"')}${path('M1094 410h23m-8-8 8 8-8 8', '#807f7a', 3)}
  <!-- Reception is on the entrance side, with storage and welcoming greenery. -->
  ${r(82, 426, 288, 224, '#d1c59c', 'opacity=".44"')}${text(94, 422, 'RECEPÇÃO', 16, '#615d43', 'letter-spacing="1"')}
  ${shelf(83, 463, 44)}${r(86, 506, 37, 83, '#a68a5f')}${r(91, 512, 27, 32, '#d1b582')}${r(91, 550, 27, 32, '#d1b582')}${r(102, 526, 7, 3, '#7b7050')}${r(102, 564, 7, 3, '#7b7050')}
  ${desk(220, 590, 'frontoffice')}${plant(317, 467, .85)}${r(314, 570, 38, 37, '#908e8a')}${r(319, 575, 28, 22, '#bcbbb8')}${r(319, 600, 5, 10, '#6e6c68')}${r(341, 600, 5, 10, '#6e6c68')}
  ${rug(420, 449, 180, 197, '#bbbab8')}${rug(660, 449, 420, 197, '#bfbebc')}
  ${r(827, 460, 88, 66, C.woodDark)}${r(827, 460, 88, 57, C.wood)}${r(832, 465, 78, 46, C.woodLight)}${r(852, 475, 35, 26, '#e8dfc0')}${r(857, 480, 24, 3, '#91908c')}${r(857, 487, 18, 3, '#b4b3b0')}
  ${desk(510, 610, 'ops', '#9d9b97')}${desk(750, 610, 'organizer', '#9f9e9b')}${desk(990, 610, 'product', '#9c9b97')}${plant(606, 490, .69)}${plant(1085, 491, .8)}
  <!-- Long library along the right wall and a quiet reading chair. -->
  ${text(1223, 451, 'BIBLIOTECA', 16, '#615d43', 'letter-spacing="1"')}${shelf(1224, 466, 280)}${shelf(1224, 522, 280)}
  ${chair(1306, 625, '#95795a', 0)}${r(1380, 593, 62, 49, '#ac895d')}${r(1380, 587, 62, 47, '#d8b987')}${r(1387, 595, 27, 25, '#e8d9b6')}${r(1391, 598, 19, 3, '#94938f')}${mug(1420, 597)}${plant(1465, 600, .8)}
  <!-- Lounge: deep sofa, two armchairs, a woven rug and a low coffee table. -->
  ${rug(82, 706, 340, 206, '#aaa9a5')}${text(92, 690, 'LOUNGE DA EQUIPE', 17, '#615d43')}
  ${shadow(95, 727, 184, 70)}${r(95, 719, 184, 70, '#4a4947')}${r(98, 723, 178, 15, '#75736f')}${r(102, 739, 53, 39, '#989692')}${r(160, 739, 53, 39, '#989692')}${r(218, 739, 53, 39, '#989692')}${r(91, 733, 13, 55, '#686662')}${r(270, 733, 13, 55, '#686662')}${r(102, 781, 168, 9, '#575652')}${r(113, 746, 25, 20, '#b7b6b3')}${r(233, 744, 25, 22, '#d3b885')}
  ${chair(358, 760, '#8c7352', 90)}${chair(353, 867, '#8c7352', 90)}
  ${shadow(144, 817, 126, 53)}${r(144, 813, 126, 54, '#9d7c51')}${r(144, 808, 126, 49, '#dfbd86')}${r(150, 813, 114, 35, '#eacc9a')}${r(164, 820, 33, 22, '#83817c')}${r(168, 823, 25, 3, '#bebdba')}${mug(225, 822)}${plant(92, 847, .77)}
  <!-- Creative end of the studio, with a project table and material shelf. -->
  ${rug(530, 694, 180, 207, '#b8b7b5')}${rug(900, 694, 180, 207, '#d0c9a7')}${desk(620, 855, 'pm', '#9c9a96')}${desk(990, 855, 'visual')}
  ${shelf(737, 705, 112)}${r(751, 779, 82, 67, '#bd9d6b')}${r(751, 774, 82, 64, '#e6c997')}${r(758, 780, 27, 26, '#f6e9c9')}${r(790, 786, 31, 21, '#a3a29e')}${r(759, 815, 61, 14, '#cfb27d')}${plant(1100, 798, .9)}
  <!-- Café kitchenette: tiled floor, cabinetry, sink, coffee machine and mugs. -->
  ${r(1202, 700, 326, 218, 'url(#doers-kitchen-tile)')}${text(1218, 687, 'CAFÉ &amp; PAUSA', 17, '#615d43')}
  ${shadow(1219, 718, 285, 66)}${r(1219, 721, 285, 67, '#9a8056')}${r(1225, 737, 84, 45, '#b2b1af')}${r(1315, 737, 84, 45, '#b2b1af')}${r(1405, 737, 93, 45, '#b2b1af')}${r(1260, 744, 14, 3, '#757470')}${r(1350, 744, 14, 3, '#757470')}${r(1444, 744, 14, 3, '#757470')}${r(1215, 710, 293, 29, '#e9dfbc')}${r(1222, 713, 278, 20, '#f2e7c8')}
  ${r(1238, 694, 48, 32, '#4b4a47')}${r(1244, 698, 36, 15, '#8f8d89')}${r(1247, 715, 8, 9, '#eae4ca')}${r(1268, 715, 8, 9, '#eae4ca')}${r(1257, 700, 8, 5, '#c7c7c5')}
  ${r(1340, 714, 57, 17, '#8e8c88')}${r(1346, 716, 45, 10, '#bab9b6')}${path('M1365 716v-17h12v7', '#73716d', 5)}${mug(1432, 714)}${mug(1456, 714, '#c1956d')}
  ${r(1223, 837, 105, 44, '#977a51')}${r(1223, 831, 105, 43, '#d7b780')}${r(1230, 836, 91, 29, '#e7cc9b')}${mug(1241, 844)}${r(1282, 840, 26, 15, '#b98b63')}${r(1286, 838, 18, 5, '#e6c891')}${chair(1370, 856, '#83817c', 90)}${plant(1453, 842, 1.07)}
  ${r(55, 920, 285, 4, '#c4a579')}${text(82, 909, 'FEITO PARA FAZER ACONTECER.', 12, '#656461', 'letter-spacing="1"')}
  </svg>`;
}
