// Monta em dist/vendor/page-icons o inventário do seletor de ícones das páginas: os emojis com nomes em português e os ícones de uma cor.
// Fontes, as duas com licença MIT: emojibase-data 18.0.0 e @phosphor-icons/core 2.1.1. Não são dependências do projeto; para refazer:
//   npm pack emojibase-data@18.0.0 @phosphor-icons/core@2.1.1, extrair cada um e rodar
//   node scripts/build-page-icons.mjs <pasta do emojibase-data> <pasta do phosphor>
import {mkdirSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';

const [emojiFrom, iconsFrom] = process.argv.slice(2).map(path => resolve(path));
const to = new URL('../dist/vendor/page-icons/', import.meta.url);
const read = (from, name) => readFileSync(from + '/' + name, 'utf8');
rmSync(to, {recursive: true, force: true});
mkdirSync(to, {recursive: true});
const write = (name, value) => writeFileSync(new URL(name, to), 'export default ' + JSON.stringify(value) + ';\n');
const first = text => text[0].toUpperCase() + text.slice(1);

// Emojis. Os mais novos que 15.1 ainda aparecem como um quadrado vazio em muitos aparelhos.
const groups = [[0, 'Pessoas', '🙂'], [1, null], [3, 'Natureza', '🌿'], [4, 'Comida e bebida', '🍎'], [6, 'Atividades', '⚽️'], [5, 'Viagens e lugares', '✈️'],
  [7, 'Objetos', '💡'], [8, 'Símbolos', '❤️'], [9, 'Bandeiras', '🏳️']];
// Palavras do trabalho que os nomes oficiais não têm.
const also = {'🚀': 'lançamento', '✅': 'concluído feito', '🔑': 'acesso', '👋': 'boas-vindas', '📎': 'anexo', '📅': 'agenda', '📈': 'crescimento vendas', '📊': 'relatório',
  '🎯': 'meta objetivo', '🔥': 'urgente', '🌱': 'começo', '🎬': 'vídeo', '🏠': 'início', '🏭': 'produção', '🚚': 'entrega logística', '⏰': 'prazo', '🔔': 'aviso',
  '🔒': 'segurança', '🔧': 'manutenção', '📦': 'estoque produto', '🧾': 'nota fiscal', '💰': 'financeiro', '💳': 'pagamento', '📣': 'marketing', '💬': 'mensagem',
  '📝': 'anotação', '📚': 'biblioteca', '🧪': 'teste', '🩺': 'saúde', '🎓': 'estudo', '🏆': 'conquista', '🤝': 'clientes parceria', '👀': 'atenção'};
const rows = JSON.parse(read(emojiFrom, 'pt/data.json')).filter(row => row.group !== undefined && row.version <= 15.1).sort((a, b) => a.order - b.order);
const emojis = [];
for (const [group, label, face] of groups) {
  const cells = rows.filter(row => row.group === group).map(row => {
    const plain = row.emoji.replace(/\ufe0f/g, ''), words = [...new Set([...(row.tags || []), also[plain]].filter(Boolean))].join(' ');
    const skins = (row.skins || []).filter(skin => typeof skin.tone === 'number').sort((a, b) => a.tone - b.tone).map(skin => skin.emoji);
    return [row.emoji, first(row.label), words, ...(skins.length === 5 ? [skins.join(' ')] : [])];
  });
  if (label) emojis.push([label, face, cells]);
  else emojis.at(-1)[2].push(...cells);
}
write('emojis.js', emojis);

// Ícones de uma cor. Marcas de empresas ficam de fora.
const sections = [['office', 'Escritório', 'briefcase'], ['commerce', 'Comércio', 'storefront'], ['finances', 'Finanças', 'coins'], ['communications', 'Comunicação', 'chat-circle'],
  ['people', 'Pessoas', 'user'], ['objects', 'Objetos', 'lightbulb'], ['maps & travel', 'Mapas e viagens', 'map-pin'], ['nature', 'Natureza', 'leaf'], ['weather', 'Tempo', 'sun'],
  ['health & wellness', 'Saúde', 'heartbeat'], ['games', 'Jogos e esporte', 'soccer-ball'], ['media', 'Mídia', 'play'], ['design', 'Design', 'palette'],
  ['technology & development', 'Tecnologia', 'code'], ['system', 'Sistema', 'gear'], ['editor', 'Texto', 'text-aa'], ['arrows', 'Setas', 'arrow-right']];
const words = Object.fromEntries(readFileSync(new URL('page-icons-pt.txt', import.meta.url), 'utf8').split('\n').filter(line => line.includes('='))
  .map(line => line.split('=').map(part => part.trim())));
const {icons} = await import(pathToFileURL(iconsFrom + '/dist/index.mjs'));
const chosen = icons.filter(icon => !icon.name.endsWith('-logo')), shapes = {}, missing = new Set();
const named = name => {
  if (words[name] !== undefined) return words[name];
  // Os nomes compostos conhecidos antes das palavras soltas: "magnifying-glass-plus" é "lupa mais".
  const parts = name.split('-'), found = [];
  for (let at = 0; at < parts.length;) {
    let size = parts.length - at;
    while (size > 1 && words[parts.slice(at, at + size).join('-')] === undefined) size--;
    const key = parts.slice(at, at + size).join('-');
    if (words[key] === undefined && !/^[a-z]$/.test(key)) missing.add(key);
    found.push(words[key] ?? key);
    at += size;
  }
  return found.filter(Boolean).join(' ');
};
const list = sections.map(([id, label, face]) => [label, face, chosen.filter(icon => (icon.categories.find(each => sections.some(([known]) => known === each)) || 'objects') === id)
  .map(icon => [icon.name, first(named(icon.name)), [icon.name.replaceAll('-', ' '), ...icon.tags.filter(tag => !tag.startsWith('*'))].join(' ')])]);
for (const {name} of chosen) (shapes[name[0]] ||= {})[name] = read(iconsFrom, `assets/fill/${name}-fill.svg`).replace(/^<svg[^>]*>|<\/svg>\s*$/g, '');
write('icons.js', list);
for (const [letter, found] of Object.entries(shapes)) write(`${letter}.js`, found);
writeFileSync(new URL('LICENSE.txt', to), `emojibase-data 18.0.0\n\n${read(emojiFrom, 'LICENSE')}\n\n@phosphor-icons/core 2.1.1\n\n${read(iconsFrom, 'LICENSE')}`);
console.log(`${emojis.reduce((sum, [, , cells]) => sum + cells.length, 0)} emojis, ${chosen.length} ícones, letras ${Object.keys(shapes).sort().join('')}`);
if (missing.size) console.log('sem tradução: ' + [...missing].sort().join(' '));
