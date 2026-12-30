/** The icons of one colour, kept by the letter they start with: a page only fetches the letters it wears. Built by scripts/build-page-icons.mjs. */
export const iconTones = [['gray', 'Cinza'], ['brown', 'Marrom'], ['orange', 'Laranja'], ['yellow', 'Amarelo'], ['green', 'Verde'],
  ['blue', 'Azul'], ['purple', 'Roxo'], ['pink', 'Rosa'], ['red', 'Vermelho']];
const waiting = new Map(), letters = new Map(), failed = new Map();

/** One file of the inventory, asked for once. The browser keeps the failure of an address: another try needs another one. */
export function inventory(file) {
  if (!waiting.has(file)) waiting.set(file, import(`./vendor/page-icons/${file}.js${failed.has(file) ? '?again=' + failed.get(file) : ''}`).then(found => {
    letters.set(file, found.default);
    return found.default;
  }, error => {
    waiting.delete(file);
    failed.set(file, (failed.get(file) || 0) + 1);
    throw error;
  }));
  return waiting.get(file);
}

export const shape = name => {
  const found = letters.get(name[0]), inside = found && Object.hasOwn(found, name) && found[name];
  return inside ? `<svg class="ws-shape" viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">${inside}</svg>` : '';
};

/** Draws an icon now or as soon as it comes. What is not in the inventory is drawn as `missing`. */
export function drawIcon(node, name, missing) {
  node.innerHTML = shape(name);
  if (node.firstChild) return;
  if (letters.has(name[0])) node.innerHTML = missing;
  else inventory(name[0]).then(() => {node.innerHTML = shape(name) || missing;}, () => {node.innerHTML = missing;});
}
