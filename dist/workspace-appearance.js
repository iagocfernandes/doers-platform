/** Icons and covers of a page. They are drawn by us, are an emoji of the system or are an image kept with the page: nothing comes from another address. */
export const coverNames = [
  ['mar', 'Mar'], ['areia', 'Areia'], ['noite', 'Noite'], ['mata', 'Mata'],
  ['ceu', 'Céu'], ['uva', 'Uva'], ['cinza', 'Cinza'], ['sol', 'Sol'],
];
/** What a page may start with; the whole inventory is in the picker (workspace-icon-picker.js). */
export const firstEmojis = [
  '🚀', '✅', '📒', '🔑', '👋', '📌', '📎', '📅', '📈', '📊', '💡', '🎯', '🔥', '⭐️', '🌱', '🌿', '🌸', '🌊', '☀️', '🌙',
  '⛅️', '❄️', '🍋', '🍎', '🥑', '☕️', '🍞', '🎨', '🎬', '🎧', '📷', '🎁', '🏠', '🏪', '🏭', '🚚', '🚲', '✈️', '🗺️', '🧭',
  '⏰', '🔔', '🔒', '🔧', '🧰', '📦', '🧾', '💰', '💳', '📣', '💬', '📝', '📚', '🗂️', '🧪', '🩺', '🎓', '🏆', '⚽️', '🎈',
  '❤️', '💙', '💚', '🧡', '🙂', '🤝', '👀',
];

const emoji = /^[\p{Emoji}\p{Emoji_Component}\u200d\ufe0f]{1,16}$/u;
const pictured = /\p{Extended_Pictographic}|\p{Regional_Indicator}|\u20e3/u;
const chosen = /^([a-z0-9-]{1,48})_([a-z]{1,16})$/, imported = /^[a-z0-9-]{1,80}_([a-z]{1,16})$/;
const tones = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'];

/** The emoji inside what somebody typed or pasted, if there is one. */
export const emojiIn = text => [...new Intl.Segmenter().segment(String(text || ''))].map(({segment}) => segment)
  .find(segment => emoji.test(segment) && pictured.test(segment)) || null;

/** The emoji, the icon of one colour or the image somebody chose, or, for a page that came from an import, the colour its icon had. */
export function iconOf(appearance) {
  if (typeof appearance?.emoji === 'string' && emoji.test(appearance.emoji)) return {emoji: appearance.emoji};
  if (typeof appearance?.icon_file === 'string') return {file: appearance.icon_file};
  const own = typeof appearance?.icon === 'string' && chosen.exec(appearance.icon);
  if (own && tones.includes(own[2])) return {icon: own[1], tone: own[2]};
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
  for (const keys of [['emoji', 'icon', 'icon_file', 'notion_icon'], ['cover', 'cover_file', 'notion_cover']]) {
    const chosen = keys.find(key => changes[key]);
    if (chosen || keys.some(key => key in changes)) for (const key of keys) if (key !== chosen) delete next[key];
  }
  if (!next.cover_file) delete next.cover_y;
  return next;
}

export const anyOf = values => values[Math.floor(Math.random() * values.length)];
