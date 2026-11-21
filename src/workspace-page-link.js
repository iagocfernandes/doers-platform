/*!
 * Adapted from PageLink.ts in Morrow by Aarav2709 and contributors.
 * https://github.com/Aarav2709/Morrow/blob/068bbdb846bc2806bcf8e43349dcb82fcbc42757/src/app/editor/PageLink.ts
 * Licensed under Apache-2.0. See vendor/MORROW-LICENSE.txt in the distribution.
 * Modified for Doers: block schema, workspace routes, edit hooks and plain-text titles.
 */
import {mergeAttributes, Node} from '@tiptap/core';

export const workspacePageId = value => typeof value === 'string' &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);

export function workspacePageLinkNode(ownerDocument, getSource) {
  const pageId = node => workspacePageId(node.attrs.pageId) ? node.attrs.pageId : null;
  const titleFor = id => {
    const title = id && getSource()?.title?.(id);
    return typeof title === 'string' && title.trim() ? title : id ? 'Página' : 'Página indisponível';
  };
  function hrefFor(id) {
    if (!id) return null;
    const address = getSource()?.href?.(id);
    if (typeof address === 'string' && address.trim()) {
      try {
        const url = new URL(address, ownerDocument.baseURI);
        if (['http:', 'https:'].includes(url.protocol) && url.origin === ownerDocument.location?.origin) {
          return address;
        }
      } catch {}
    }
    return '#work/pages/' + id;
  }

  return Node.create({
    name: 'workspacePageLink',
    group: 'block',
    atom: true,
    selectable: true,
    draggable: true,

    addAttributes() {
      return {
        pageId: {
          default: null,
          parseHTML: element => element.getAttribute('data-page-id'),
          renderHTML: attrs => attrs.pageId ? {'data-page-id': attrs.pageId} : {},
        },
      };
    },

    parseHTML() {
      return [{
        tag: 'a[data-workspace-page-link][data-page-id]',
        getAttrs: element => workspacePageId(element.getAttribute('data-page-id')) ? {} : false,
      }];
    },

    renderHTML({node, HTMLAttributes}) {
      const id = pageId(node);
      return [
        'a',
        mergeAttributes(HTMLAttributes, {
          'data-workspace-page-link': '',
          href: hrefFor(id),
          class: 'workspace-page-link',
        }),
        titleFor(id),
      ];
    },

    renderText({node}) {
      return titleFor(pageId(node));
    },

    addNodeView() {
      return ({node}) => {
        let current = node;
        const dom = ownerDocument.createElement('a');
        dom.className = 'workspace-page-link';
        dom.contentEditable = 'false';
        dom.dataset.workspacePageLink = '';
        const refresh = () => {
          const id = pageId(current);
          const title = titleFor(id);
          const icon = id && getSource()?.icon?.(id);
          dom.replaceChildren();
          if (icon?.nodeType === 1) dom.append(icon);
          dom.append(ownerDocument.createTextNode(title));
          dom.title = title;
          if (id) {
            dom.setAttribute('href', hrefFor(id));
            dom.tabIndex = 0;
            dom.dataset.pageId = id;
          } else {
            dom.removeAttribute('href');
            dom.removeAttribute('tabindex');
            delete dom.dataset.pageId;
          }
          if (current.attrs.blockId) dom.dataset.blockId = current.attrs.blockId;
          else delete dom.dataset.blockId;
        };
        function openPage(event) {
          if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          const id = pageId(current), source = getSource();
          if (id && source?.open) {
            event.preventDefault();
            source.open(id);
          }
        }
        dom.addEventListener('click', event => {if (event.button === 0) openPage(event);});
        dom.addEventListener('keydown', event => {
          if (event.key === 'Enter' && !event.isComposing) openPage(event);
        });
        refresh();
        const unsubscribe = getSource()?.subscribe?.(refresh);
        return {
          dom,
          update(updated) {
            if (updated.type !== current.type) return false;
            current = updated;
            refresh();
            return true;
          },
          // The link owns its pointer sequence, including the press before navigation.
          // A ProseMirror node selection can otherwise outlive the document being left.
          stopEvent: event => ['pointerdown', 'mousedown', 'mouseup', 'click', 'auxclick', 'keydown'].includes(event.type),
          ignoreMutation: () => true,
          destroy: () => unsubscribe?.(),
        };
      };
    },
  });
}
