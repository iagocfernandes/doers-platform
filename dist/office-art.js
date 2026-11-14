// Original pixel-art illustrations for the office prototype.
const rect = (x, y, w, h, fill, extra = '') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" ${extra}/>`;

function desk(x, y, accent = '#65a8a0') {
  return `<g transform="translate(${x} ${y})">
    <rect x="3" y="10" width="130" height="57" rx="3" fill="#8a9b9d" opacity=".19"/>
    ${rect(4, 47, 8, 17, '#a87f60')}${rect(118, 47, 8, 17, '#a87f60')}
    ${rect(0, 0, 130, 52, '#9d765b')}${rect(0, 0, 130, 46, '#dfbd94')}${rect(4, 4, 122, 38, '#ecd1a9')}
    ${rect(5, 42, 120, 4, '#d0a67c')}${rect(47, 9, 40, 25, '#334e59')}${rect(50, 12, 34, 19, '#7fb6ba')}
    ${rect(53, 15, 20, 2, '#d9ebdf')}${rect(53, 19, 26, 2, '#b5dbd3')}${rect(53, 23, 15, 2, '#b5dbd3')}
    ${rect(64, 34, 6, 5, '#435d61')}${rect(58, 38, 18, 3, '#718785')}
    ${rect(16, 11, 17, 13, '#f5e8cc')}${rect(18, 14, 13, 2, accent)}${rect(18, 18, 9, 2, '#c1b9a1')}
    ${rect(101, 11, 11, 11, '#f7f2df')}${rect(104, 14, 5, 5, '#8d6a52')}${rect(112, 14, 3, 5, '#f7f2df')}
    ${rect(88, 31, 14, 5, '#718c88')}${rect(91, 28, 8, 3, '#a9c6bc')}
  </g>`;
}
function plant(x, y, scale = 1) {
  return `<g transform="translate(${x} ${y}) scale(${scale})">${rect(3, 28, 26, 5, '#8c9a91', 'opacity=".18"')}${rect(7, 23, 18, 11, '#c78d6c')}${rect(5, 20, 22, 5, '#dbab87')}${rect(14, 6, 3, 16, '#527d65')}${rect(5, 4, 10, 8, '#6b9b75')}${rect(1, 8, 10, 7, '#7aaa7f')}${rect(16, 2, 9, 10, '#527e68')}${rect(21, 8, 10, 7, '#70a681')}${rect(10, 0, 7, 8, '#91b48b')}</g>`;
}
function chair(x, y, rotate = 0) {
  return `<g transform="translate(${x} ${y}) rotate(${rotate})">${rect(-16, -12, 32, 27, '#9caea9', 'opacity=".2"')}${rect(-15, -13, 30, 23, '#718f8a')}${rect(-12, -10, 24, 17, '#a7c4b8')}${rect(-15, 8, 30, 5, '#5b7775')}${rect(-10, 13, 5, 5, '#667a78')}${rect(5, 13, 5, 5, '#667a78')}</g>`;
}

export function officeBackground() {
  const planks = Array.from({length: 15}, (_, i) => `<path d="M40 ${72 + i * 34}H920" stroke="#d9c39f" stroke-width="1" opacity=".45"/>`).join('');
  const seams = Array.from({length: 14}, (_, i) => `<path d="M${85 + (i % 3) * 95} ${72+i*34}v34 M${400 + (i % 4) * 74} ${72+i*34}v34 M${720 + (i % 2) * 95} ${72+i*34}v34" stroke="#d4bc98" opacity=".32"/>`).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 600" aria-hidden="true" shape-rendering="crispEdges">
  <rect width="960" height="600" fill="#e9eeec"/>
  <rect x="31" y="48" width="898" height="520" rx="5" fill="#a7b5b3" opacity=".2"/>
  <rect x="40" y="55" width="880" height="500" fill="#ead8ba"/>
  ${planks}${seams}
  <!-- Perimeter and architectural ledges -->
  ${rect(40,55,880,15,'#667e84')}${rect(40,70,880,6,'#b7c9c4')}${rect(40,55,12,500,'#71888b')}${rect(908,55,12,500,'#71888b')}${rect(40,543,880,12,'#71888b')}${rect(52,537,856,6,'#c9b997')}
  <!-- Top windows, deep frames and reflected light -->
  <g>${rect(80,55,152,12,'#445f69')}${rect(85,57,142,8,'#a8d0ce')}${rect(153,55,5,12,'#637f85')}
  ${rect(255,55,152,12,'#445f69')}${rect(260,57,142,8,'#a8d0ce')}${rect(328,55,5,12,'#637f85')}
  ${rect(430,55,115,12,'#445f69')}${rect(435,57,105,8,'#a8d0ce')}${rect(486,55,5,12,'#637f85')}
  ${rect(640,55,108,12,'#445f69')}${rect(645,57,98,8,'#a8d0ce')}${rect(692,55,5,12,'#637f85')}
  ${rect(768,55,108,12,'#445f69')}${rect(773,57,98,8,'#a8d0ce')}${rect(820,55,5,12,'#637f85')}</g>
  <!-- Quiet woven rugs beneath workstations -->
  <rect x="84" y="118" width="405" height="260" fill="#d7d8c9" opacity=".38"/>
  <path d="M93 126H480M93 370H480" stroke="#b8c8bb" stroke-width="2" opacity=".7"/>
  ${rect(72,86,50,18,'#688d88')}
  <text x="80" y="99" fill="#f4f3df" font-family="monospace" font-size="10" font-weight="bold" letter-spacing="2">FOCO</text>
  <!-- Shelves and objects -->
  ${rect(485,84,63,18,'#a78366')}${rect(489,79,7,11,'#668d8a')}${rect(498,76,7,14,'#dcae7d')}${rect(507,80,7,10,'#e9d7b2')}${rect(517,77,8,13,'#879c88')}${rect(527,82,15,8,'#d2bd9b')}
  ${desk(115,148)}${desk(300,148,'#d29a75')}${desk(115,308,'#94aa85')}
  ${plant(515,315,.85)}${plant(62,354,.8)}
  <!-- Meeting room glass divider and room title -->
  ${rect(590,75,8,225,'#718a8a')}${rect(598,75,3,225,'#bed2c9')}${rect(590,75,316,7,'#718a8a')}
  ${rect(608,87,184,21,'#688d88')}
  <text x="617" y="101" fill="#f4f3df" font-family="monospace" font-size="10" font-weight="bold" letter-spacing="1">SALA DE REUNIÃO</text>
  <rect x="628" y="129" width="246" height="188" fill="#c6d4c6" opacity=".46"/>
  <path d="M637 138H865M637 308H865" stroke="#a7bfb1" stroke-width="2"/>
  <!-- Table and chairs leave the specified avatar destinations clear -->
  ${chair(712,153,180)}${chair(788,153,180)}
  <rect x="681" y="186" width="145" height="65" fill="#8c9b90" opacity=".2"/>
  ${rect(678,179,145,65,'#9b775d')}${rect(678,179,145,57,'#d4ac80')}${rect(683,184,135,47,'#e8cba2')}${rect(688,228,125,4,'#cda67e')}
  ${rect(724,195,42,22,'#f1e7d1')}${rect(728,199,26,2,'#91ada2')}${rect(728,204,32,2,'#b7c6b5')}${rect(728,209,21,2,'#b7c6b5')}
  ${rect(781,198,9,9,'#f8f1df')}${rect(783,200,5,5,'#a27d60')}${rect(706,202,8,8,'#729f92')}
  ${plant(867,92,.75)}
  <!-- Corridor details remain against the perimeter -->
  ${rect(53,414,73,14,'#c5ac88')}${rect(57,410,65,5,'#e4cda8')}${rect(65,398,7,12,'#739a88')}${rect(74,395,8,15,'#b98e72')}${rect(84,400,7,10,'#e9d5b7')}
  ${rect(495,410,56,8,'#a88263')}${rect(499,396,7,14,'#6c9689')}${rect(508,400,6,10,'#e4bd8f')}${rect(516,394,7,16,'#b57f67')}${rect(525,399,6,11,'#91a797')}${rect(533,397,12,13,'#dfc29d')}
  <!-- Lounge: furniture along edges, open destination at 740,480 -->
  ${rect(617,397,55,19,'#688d88')}
  <text x="625" y="410" fill="#f4f3df" font-family="monospace" font-size="10" font-weight="bold" letter-spacing="2">CAFÉ</text>
  ${rect(624,423,75,41,'#a88567')}${rect(624,419,75,38,'#e4c29a')}${rect(628,423,67,29,'#f0d6af')}
  ${rect(635,429,18,14,'#566e70')}${rect(638,431,12,8,'#a6bfb2')}${rect(640,444,8,3,'#7e9490')}${rect(663,428,9,12,'#f4f1e3')}${rect(675,428,9,12,'#f4f1e3')}
  <rect x="782" y="454" width="101" height="76" fill="#b9cbbd" opacity=".5"/>
  ${rect(794,478,83,42,'#819c92')}${rect(794,474,83,38,'#9db9a8')}${rect(798,479,75,25,'#b5c9b7')}${rect(800,508,71,5,'#6f8b83')}${rect(802,514,6,8,'#6f8076')}${rect(863,514,6,8,'#6f8076')}
  ${rect(804,483,25,16,'#d3ddc9')}${rect(840,483,25,16,'#d3ddc9')}
  ${plant(877,410,.8)}
  <!-- restrained wayfinding -->
  <text x="65" y="530" fill="#a29880" font-family="monospace" font-size="9" letter-spacing="2">DOERS · OFFICE</text>
  </svg>`;
}

export function agentSprite(kind = 'steve') {
  const palettes = {
    steve: { hair: '#303d42', skin: '#dba985', shade: '#b97e66', clothes: '#4e8d88', light: '#80b4a6', pants: '#3d5960' },
    marina: { hair: '#89513e', skin: '#e7b792', shade: '#bf846d', clothes: '#82739e', light: '#ac9fc0', pants: '#554d6a' },
    eduardo: { hair: '#333b38', skin: '#946448', shade: '#754a39', clothes: '#c49551', light: '#dfb873', pants: '#4d5b58' },
  };
  const p = palettes[kind] || palettes.steve;
  const longHair = kind === 'marina' ? `${rect(7,8,4,14,p.hair)}${rect(21,8,4,14,p.hair)}` : '';
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 44" aria-hidden="true" shape-rendering="crispEdges">
    <ellipse cx="16" cy="41" rx="11" ry="2" fill="#334f4c" opacity=".18"/>
    ${longHair}${rect(10,3,12,2,p.hair)}${rect(7,5,18,6,p.hair)}${rect(8,9,16,10,p.skin)}${rect(10,18,12,3,p.skin)}
    ${rect(8,7,16,3,p.hair)}${rect(8,10,3,3,p.hair)}${rect(13,13,2,2,'#394342')}${rect(19,13,2,2,'#394342')}${rect(14,17,5,1,p.shade)}
    ${rect(6,22,20,13,p.clothes)}${rect(4,24,4,11,p.clothes)}${rect(24,24,4,11,p.clothes)}${rect(4,34,4,3,p.skin)}${rect(24,34,4,3,p.skin)}
    ${rect(12,22,8,10,'#f4edda')}${rect(10,22,3,12,p.light)}${rect(19,22,3,12,p.light)}${rect(14,33,4,2,p.shade)}
    ${rect(9,35,6,5,p.pants)}${rect(17,35,6,5,p.pants)}${rect(8,40,8,2,'#354b4a')}${rect(17,40,8,2,'#354b4a')}
  </svg>`;
}
