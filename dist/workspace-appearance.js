/** Icons and covers of a page. They are drawn by us, are an emoji of the system or are an image kept with the page: nothing comes from another address. */
export const coverNames = [
  ['mar', 'Mar'], ['areia', 'Areia'], ['noite', 'Noite'], ['mata', 'Mata'],
  ['ceu', 'Céu'], ['uva', 'Uva'], ['cinza', 'Cinza'], ['sol', 'Sol'],
];
/** Each emoji and the words that find it. */
export const pageEmojis = [
  ['🚀', 'Foguete, lançamento'], ['✅', 'Certo, concluído'], ['📒', 'Caderno'], ['🔑', 'Chave, acesso'], ['👋', 'Olá, boas-vindas'],
  ['📌', 'Alfinete, fixar'], ['📎', 'Clipe, anexo'], ['📅', 'Calendário, agenda'], ['📈', 'Crescimento, vendas'], ['📊', 'Gráfico, relatório'],
  ['💡', 'Ideia, lâmpada'], ['🎯', 'Alvo, meta'], ['🔥', 'Fogo, urgente'], ['⭐️', 'Estrela'], ['🌱', 'Broto, começo'],
  ['🌿', 'Folha, planta'], ['🌸', 'Flor'], ['🌊', 'Onda, mar'], ['☀️', 'Sol'], ['🌙', 'Lua, noite'],
  ['⛅️', 'Nuvem, tempo'], ['❄️', 'Neve, frio'], ['🍋', 'Limão'], ['🍎', 'Maçã'], ['🥑', 'Abacate'],
  ['☕️', 'Café'], ['🍞', 'Pão'], ['🎨', 'Pintura, arte'], ['🎬', 'Cinema, vídeo'], ['🎧', 'Fone, música'],
  ['📷', 'Câmera, foto'], ['🎁', 'Presente'], ['🏠', 'Casa, início'], ['🏪', 'Loja'], ['🏭', 'Fábrica, produção'],
  ['🚚', 'Caminhão, entrega'], ['🚲', 'Bicicleta'], ['✈️', 'Avião, viagem'], ['🗺️', 'Mapa'], ['🧭', 'Bússola, direção'],
  ['⏰', 'Despertador, prazo'], ['🔔', 'Sino, aviso'], ['🔒', 'Cadeado, segurança'], ['🔧', 'Ferramenta, manutenção'], ['🧰', 'Caixa de ferramentas'],
  ['📦', 'Caixa, estoque, produto'], ['🧾', 'Recibo, nota'], ['💰', 'Dinheiro, financeiro'], ['💳', 'Cartão, pagamento'], ['📣', 'Megafone, marketing'],
  ['💬', 'Conversa, mensagem'], ['📝', 'Anotação, texto'], ['📚', 'Livros, biblioteca'], ['🗂️', 'Arquivo, pastas'], ['🧪', 'Teste, laboratório'],
  ['🩺', 'Saúde'], ['🎓', 'Formatura, estudo'], ['🏆', 'Troféu, conquista'], ['⚽️', 'Futebol, esporte'], ['🎈', 'Balão, festa'],
  ['❤️', 'Coração vermelho'], ['💙', 'Coração azul'], ['💚', 'Coração verde'], ['🧡', 'Coração laranja'], ['🙂', 'Sorriso'],
  ['🤝', 'Aperto de mãos, clientes'], ['👀', 'Olhos, atenção'],
];

const emoji = /^[\p{Emoji}\p{Emoji_Component}\u200d\ufe0f]{1,16}$/u;
const pictured = /\p{Extended_Pictographic}|\p{Regional_Indicator}/u;
const imported = /^[a-z0-9-]{1,80}_([a-z]{1,16})$/;
const tones = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'];

/** The emoji inside what somebody typed or pasted, if there is one. */
export const emojiIn = text => [...new Intl.Segmenter().segment(String(text || ''))].map(({segment}) => segment)
  .find(segment => emoji.test(segment) && pictured.test(segment)) || null;

/** The emoji or the image somebody chose, or, for a page that came from an import, the colour its icon had. */
export function iconOf(appearance) {
  if (typeof appearance?.emoji === 'string' && emoji.test(appearance.emoji)) return {emoji: appearance.emoji};
  if (typeof appearance?.icon_file === 'string') return {file: appearance.icon_file};
  const tone = typeof appearance?.notion_icon === 'string' && imported.exec(appearance.notion_icon)?.[1];
  return tone ? {tone: tones.includes(tone) ? tone : 'gray'} : null;
}

/** An image of the page, or one of our covers. A page that came with a cover from elsewhere always gets the same one of ours; what it had stays stored. */
export function coverOf(appearance) {
  if (typeof appearance?.cover_file === 'string') return {file: appearance.cover_file, y: appearance.cover_y ?? 50};
  if (coverNames.some(([name]) => name === appearance?.cover)) return {name: appearance.cover};
  if (typeof appearance?.notion_cover !== 'string' || !appearance.notion_cover) return null;
  const sum = [...appearance.notion_cover].reduce((total, letter) => total + letter.codePointAt(0), 0);
  return {name: coverNames[sum % coverNames.length][0]};
}

/** What the page wears after a change: one icon and one cover, and the height only of an image. */
export function dressed(appearance, changes) {
  const next = {...appearance, ...changes};
  for (const keys of [['emoji', 'icon_file', 'notion_icon'], ['cover', 'cover_file', 'notion_cover']]) {
    const chosen = keys.find(key => changes[key]);
    if (chosen || keys.some(key => key in changes)) for (const key of keys) if (key !== chosen) delete next[key];
  }
  if (!next.cover_file) delete next.cover_y;
  return next;
}

export const anyOf = values => values[Math.floor(Math.random() * values.length)];
