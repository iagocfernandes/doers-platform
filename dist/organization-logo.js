import {escapeHTML as esc} from './ui.js';

export const ORGANIZATION_LOGO_MAX_LENGTH = 98304;
const mascotURL = new URL('./assets/doers-symbol.png', import.meta.url).href;

export function isOrganizationLogo(value) {
  return typeof value === 'string' && value.length <= ORGANIZATION_LOGO_MAX_LENGTH &&
    /^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/]*={0,2}$/.test(value);
}

// Only inline PNG thumbnails are rendered; never load a caller-provided remote URL.
export function renderOrganizationMark(organization) {
  if (isOrganizationLogo(organization?.logo_data_url)) {
    return `<img class="workspace-logo" src="${esc(organization.logo_data_url)}" width="28" height="28" alt="" aria-hidden="true">`;
  }
  const name = String(organization?.name || '');
  if (name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toLocaleLowerCase('pt-BR') === 'doers') {
    return `<img class="workspace-mascot" src="${mascotURL}" width="22" height="22" alt="" aria-hidden="true">`;
  }
  return esc(Array.from(name)[0]?.toLocaleUpperCase('pt-BR') || '');
}

export async function prepareOrganizationLogo(file, doc = document) {
  if (!file || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    throw new Error('Escolha uma imagem PNG, JPG ou WebP.');
  }
  if (!file.size || file.size > 5 * 1024 * 1024) {
    throw new Error('Escolha uma imagem de até 5 MB.');
  }
  const view = doc.defaultView;
  const source = await new Promise((resolve, reject) => {
    const reader = new view.FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reader.onabort = () => reject(new Error('Não foi possível ler a imagem. Escolha outro arquivo.'));
    reader.readAsDataURL(file);
  });
  const image = await new Promise((resolve, reject) => {
    const image = new view.Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error('Não foi possível abrir a imagem. Escolha outro arquivo.'));
    image.src = source;
  });
  const width = image.naturalWidth, height = image.naturalHeight;
  if (!width || !height || width * height > 40000000) {
    throw new Error('Essa imagem é grande demais. Escolha uma versão menor.');
  }
  // Preserve the whole image and its transparency, with a small, fixed-size payload.
  const canvas = doc.createElement('canvas');
  canvas.width = canvas.height = 128;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Não foi possível preparar a imagem neste navegador.');
  const scale = Math.min(128 / width, 128 / height);
  context.drawImage(image, (128 - width * scale) / 2, (128 - height * scale) / 2, width * scale, height * scale);
  const result = canvas.toDataURL('image/png');
  if (!isOrganizationLogo(result)) throw new Error('Não foi possível preparar a imagem. Escolha outro arquivo.');
  return result;
}
