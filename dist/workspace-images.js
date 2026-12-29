const maxSource = 40 * 1024 * 1024;
export const imageAccept = 'image/*';

/** A picture ready to send: turned the right way, no larger than it needs to be, as PNG when part of it is transparent and as JPEG otherwise. */
export async function fitImage(file, {side = 1600, doc = document} = {}) {
  if (!file?.type?.startsWith('image/') || file.size > maxSource) throw Error('Escolha uma imagem de até 40 MB.');
  let picture;
  try {
    picture = await doc.defaultView.createImageBitmap(file);
  } catch {
    throw Error('Este navegador não abre este formato. Envie a imagem em PNG ou JPEG.');
  }
  try {
    const scale = Math.min(1, side / Math.max(picture.width, picture.height));
    const canvas = doc.createElement('canvas');
    canvas.width = Math.max(1, Math.round(picture.width * scale));
    canvas.height = Math.max(1, Math.round(picture.height * scale));
    const paper = canvas.getContext('2d', {willReadFrequently: true});
    paper.imageSmoothingQuality = 'high';
    paper.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const clear = file.type !== 'image/jpeg' && paper.getImageData(0, 0, canvas.width, canvas.height).data.some((value, index) => index % 4 === 3 && value < 250);
    const type = clear ? 'image/png' : 'image/jpeg';
    const blob = await new Promise(resolve => canvas.toBlob(resolve, type, .84));
    if (!blob) throw Error('Não deu para preparar esta imagem.');
    const name = (file.name || 'imagem').replace(/\.[^.]*$/, '').slice(0, 100) || 'imagem';
    return new doc.defaultView.File([blob], name + (clear ? '.png' : '.jpg'), {type});
  } finally {
    picture.close();
  }
}

/** One choice of the person among their own files. Nothing chosen gives null. */
export function pickImage(host) {
  return new Promise(resolve => {
    const input = host.ownerDocument.createElement('input');
    input.type = 'file';
    input.accept = imageAccept;
    input.hidden = true;
    input.dataset.workspaceImage = '';
    const done = file => {
      input.remove();
      resolve(file || null);
    };
    input.addEventListener('change', () => done(input.files[0]));
    input.addEventListener('cancel', () => done());
    host.append(input);
    input.click();
  });
}

/** The pictures of pages and records. Each is read once, a few at a time and only when it comes near the screen. */
export function createImageStore({requestFile, win = window}) {
  const found = new Map(), waiting = [], watched = new Map();
  let running = 0, dead = false;
  const pathOf = (pageId, fileId) => `/workspace-pages/${pageId}/files/${fileId}/content?inline=true`;

  function pump() {
    while (running < 4 && waiting.length) {
      const {pageId, fileId, resolve, reject} = waiting.shift();
      running++;
      Promise.resolve().then(() => requestFile(pathOf(pageId, fileId))).then(blob => {
        if (dead || !blob?.type?.startsWith('image/')) throw Error('A imagem não abriu.');
        resolve(win.URL.createObjectURL(blob));
      }).catch(reject).finally(() => {
        running--;
        pump();
      });
    }
  }

  function load(pageId, fileId) {
    if (!found.has(fileId)) {
      const wanted = new Promise((resolve, reject) => waiting.push({pageId, fileId, resolve, reject}));
      found.set(fileId, wanted);
      wanted.catch(() => found.delete(fileId));
      pump();
    }
    return found.get(fileId);
  }

  const near = win.IntersectionObserver ? new win.IntersectionObserver(entries => {
    for (const {isIntersecting, target} of entries) if (isIntersecting) begin(target);
  }, {rootMargin: '500px'}) : null;

  function begin(image) {
    const wanted = watched.get(image);
    watched.delete(image);
    near?.unobserve(image);
    if (wanted) load(wanted.pageId, wanted.fileId).then(url => {
      image.addEventListener('load', () => image.classList.add('is-ready'), {once: true});
      image.src = url;
    }, () => image.classList.add('is-missing'));
  }

  return {
    load,
    /** An `img` that fills in by itself. */
    draw(doc, pageId, fileId, {className = '', alt = '', soon = false} = {}) {
      const image = doc.createElement('img');
      image.className = 'ws-image ' + className;
      image.alt = alt;
      image.draggable = false;
      image.decoding = 'async';
      watched.set(image, {pageId, fileId});
      if (soon || !near || found.has(fileId)) begin(image);
      else near.observe(image);
      return image;
    },
    /** What was just sent from here is already known. */
    put(fileId, blob) {
      if (!found.has(fileId)) found.set(fileId, Promise.resolve(win.URL.createObjectURL(blob)));
    },
    destroy() {
      dead = true;
      near?.disconnect();
      watched.clear();
      for (const url of found.values()) url.then(value => win.URL.revokeObjectURL(value), () => {});
      found.clear();
    },
  };
}
