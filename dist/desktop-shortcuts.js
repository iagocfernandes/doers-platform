export const desktopPageCommand = 'doers:desktop-page-command';

const commandsByKey = {'[': 'back', ']': 'forward', n: 'new-page', l: 'copy-page-link'};
const commands = new Set(Object.values(commandsByKey));
const modalOrPopup = [
  '#sidebar.open', '.office-nav-open', 'dialog[open]', '[role="dialog"]',
  '[role="menu"]', '.workspace-pages__menu[open]', '.task-block-menu',
  '.shell-picker-menu', '[data-work-property-popup]', '.wk-date-picker',
].join(', ');

export function isEditingShortcutTarget(target) {
  return Boolean(target?.closest?.('input, textarea, select, [role="grid"], [role="textbox"]') ||
    target?.closest?.('[contenteditable]:not([contenteditable="false"])'));
}

export function installDesktopShortcuts(doc) {
  const win = doc.defaultView;
  if (win.__DOERS_DESKTOP__ !== true) return;

  let compositionTarget = null;
  const finishComposition = () => {compositionTarget = null;};
  doc.addEventListener('compositionstart', event => {compositionTarget = event.target;}, true);
  doc.addEventListener('compositionend', finishComposition, true);
  win.addEventListener('blur', finishComposition);

  function run(command, target) {
    if (!commands.has(command) || compositionTarget?.isConnected || isEditingShortcutTarget(target) ||
        [...doc.querySelectorAll(modalOrPopup)].some(node => !node.closest('[hidden], [inert], [aria-hidden="true"]'))) return false;
    const pageCommand = new win.CustomEvent(desktopPageCommand, {detail: command, cancelable: true});
    if (!doc.dispatchEvent(pageCommand)) return true;
    if (command === 'back') win.history.back();
    else if (command === 'forward') win.history.forward();
    else return false;
    return true;
  }

  doc.addEventListener('doers:desktop-menu-command', event => run(event.detail, doc.activeElement));
  win.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || event.altKey || event.shiftKey) return;
    const mod = /Mac/.test(win.navigator.platform) ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (mod && run(commandsByKey[event.key.toLowerCase()], event.composedPath()[0])) event.preventDefault();
  });
}
