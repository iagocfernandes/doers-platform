/** The buttons of a cover stay out of sight: they come with the mouse, or with a tap on the cover when there is none. */
import assert from 'node:assert/strict';
import {openWork} from './support/work-browser.mjs';

async function run(options, name) {
  const app = await openWork(options);
  const {page, workspace, button, title, titled, shot, errors, elsewhere, failed} = app;
  const cover = workspace.locator('.workspace-pages__cover'), tools = cover.locator(':scope > div');
  // On a phone the note of the save is not on the screen.
  const saved = () => workspace.locator('.workspace-pages__save-status[data-state="saved"]').filter({hasText: /^Editado agora$/}).waitFor({state: 'attached'});
  const shown = value => page.waitForFunction(value => getComputedStyle(document.querySelector('.workspace-pages__cover > div')).opacity === value, value ? '1' : '0');
  await titled('Início da equipe');
  // Before Safari 18.2 a click does not say that a finger made it.
  if (options.old) await page.evaluate(() => {
    const {get} = Object.getOwnPropertyDescriptor(PointerEvent.prototype, 'pointerType');
    Object.defineProperty(PointerEvent.prototype, 'pointerType', {get() {return this.type === 'click' ? undefined : get.call(this);}});
  });
  if (!options.touch) await title.hover();
  await button('Adicionar capa').click();
  await saved();
  if (options.touch) await title.tap();
  else {
    await title.click();
    await title.hover();
  }
  await shown(false);
  await shot(name + '-parada');
  if (options.touch) {
    // Even where a button is hidden, the first tap only shows it.
    const box = await tools.getByRole('button', {name: 'Remover'}).boundingBox();
    const middle = [box.x + box.width / 2, box.y + box.height / 2];
    await page.touchscreen.tap(...middle);
    await shown(true);
    assert.equal(await cover.isVisible(), true, 'o primeiro toque não remove a capa');
    await shot(name + '-tocada');
    await title.tap();
    await shown(false);
    await cover.tap({position: {x: 40, y: 40}});
    await shown(true);
    await button('Trocar capa').tap();
    await workspace.getByRole('option', {name: 'Enviar imagem'}).or(workspace.getByRole('menuitem', {name: 'Enviar imagem'})).waitFor();
    await page.keyboard.press('Escape');
    await title.tap();
    await shown(false);
    await cover.tap({position: {x: 40, y: 40}});
    await shown(true);
    await page.touchscreen.tap(...middle);
  } else {
    await cover.hover({position: {x: 40, y: 40}});
    await shown(true);
    await title.hover();
    await shown(false);
    // With the keyboard they come with the focus.
    await tools.getByRole('button', {name: 'Remover'}).focus();
    await shown(true);
    await page.keyboard.press('Enter');
  }
  await cover.waitFor({state: 'hidden'});
  await saved();
  assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
  await app.end();
}

await Promise.all([
  run({width: 390, height: 844, touch: true}, 'capa-390'),
  run({width: 390, height: 844, touch: true, scheme: 'dark'}, 'capa-390-escuro'),
  run({width: 390, height: 844, touch: true, old: true}, 'capa-390-safari-antigo'),
  run({width: 640, height: 844}, 'capa-640'),
  run({}, 'capa-1440'),
]);
console.log('ok cover buttons only when called');
