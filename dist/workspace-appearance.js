/** Icons and covers of a page. Everything here is drawn by us or is the emoji of the system: nothing comes from another address. */
export const coverNames = [
  ['mar', 'Mar'], ['areia', 'Areia'], ['noite', 'Noite'], ['mata', 'Mata'],
  ['ceu', 'Céu'], ['uva', 'Uva'], ['cinza', 'Cinza'], ['sol', 'Sol'],
];
export const pageEmojis = ('🚀 ✅ 📒 🔑 👋 📌 📎 📅 📈 📊 💡 🎯 🔥 ⭐️ 🌱 🌿 🌸 🌊 ☀️ 🌙 ⛅️ ❄️ 🍋 🍎 🥑 ☕️ 🍞 🎨 🎬 🎧 📷 🎁 🏠 🏪 🏭 🚚 ' +
  '🚲 ✈️ 🗺️ 🧭 ⏰ 🔔 🔒 🔧 🧰 📦 🧾 💰 💳 📣 💬 📝 📚 🗂️ 🧪 🩺 🎓 🏆 ⚽️ 🎈 ❤️ 💙 💚 🧡 🙂 🤝 👀').split(' ');

const emoji = /^[\p{Emoji}\p{Emoji_Component}\u200d\ufe0f]{1,16}$/u;
const imported = /^[a-z0-9-]{1,80}_([a-z]{1,16})$/;
const tones = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'];

/** The emoji somebody chose, or, for a page that came from an import, the colour its icon had. */
export function iconOf(appearance) {
  if (typeof appearance?.emoji === 'string' && emoji.test(appearance.emoji)) return {emoji: appearance.emoji};
  const tone = typeof appearance?.notion_icon === 'string' && imported.exec(appearance.notion_icon)?.[1];
  return tone ? {tone: tones.includes(tone) ? tone : 'gray'} : null;
}

/** A page that came with a cover from elsewhere always gets the same one of ours; what it had stays stored. */
export function coverOf(appearance) {
  if (coverNames.some(([name]) => name === appearance?.cover)) return appearance.cover;
  if (typeof appearance?.notion_cover !== 'string' || !appearance.notion_cover) return null;
  const sum = [...appearance.notion_cover].reduce((total, letter) => total + letter.codePointAt(0), 0);
  return coverNames[sum % coverNames.length][0];
}

export const anyOf = values => values[Math.floor(Math.random() * values.length)];
