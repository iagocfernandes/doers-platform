import {Extension, Mark} from '@tiptap/core';
import {Plugin} from '@tiptap/pm/state';
import {Code} from '@tiptap/extension-code';
import {Link} from '@tiptap/extension-link';
import {Underline} from '@tiptap/extension-underline';

/** The same names and addresses that backend/work_document.py accepts. */
export const hues = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'];
const colors = new Set(hues.flatMap(hue => [hue, hue + '_background']));
export const coloredBlocks = ['paragraph', 'heading', 'blockquote', 'listItem', 'taskItem', 'workspaceToggle', 'workspaceCallout'];
const id = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const inside = new RegExp(`^#work/(pages|tasks|databases)/(${id})(?:/(${id}))?$`);
const outside = /^(?:https?:\/\/[^\s<>"\\]+|mailto:[^\s<>"\\]+@[^\s<>"\\]+)$/;

export const safeLink = value => typeof value === 'string' && value.length <= 2000 && (inside.test(value) || outside.test(value));

/** What somebody typed or pasted as the address of a link, or '' when it is not one. An address of this panel becomes the short one. */
export function linkFrom(value, doc) {
  let text = String(value || '').trim();
  if (safeLink(text) && !text.includes('/#work/')) return text;
  if (/^[^\s@:/]+@[^\s@/]+\.[^\s@/]+$/.test(text)) text = 'mailto:' + text;
  else if (/^[\w-]+(\.[\w-]+)+([/?#:]\S*)?$/.test(text)) text = 'https://' + text;
  if (!safeLink(text)) return '';
  try {
    const url = new URL(text), here = doc?.location;
    if (here && url.origin === here.origin && url.pathname === here.pathname && inside.test(url.hash)) return url.hash;
    return safeLink(url.href) ? url.href : '';
  } catch {
    return '';
  }
}

const TextColor = Mark.create({
  name: 'textColor',
  addAttributes() {
    return {color: {default: null, parseHTML: el => el.dataset.textColor, renderHTML: ({color}) => ({'data-text-color': color, 'data-color': color})}};
  },
  parseHTML() {return [{tag: 'span[data-text-color]', getAttrs: el => colors.has(el.dataset.textColor) ? null : false}];},
  renderHTML({HTMLAttributes}) {return ['span', HTMLAttributes, 0];},
});

const BlockColor = Extension.create({
  name: 'blockColor',
  addGlobalAttributes() {
    return [{types: coloredBlocks, attributes: {color: {
      default: null,
      parseHTML: el => colors.has(el.dataset.color) && !el.dataset.textColor ? el.dataset.color : null,
      renderHTML: ({color}) => color ? {'data-color': color} : {},
    }}}];
  },
});

/** Link, underline and colors. Everyone reads them; only who has the ways to make them (`authoring`) also gets them by typing or pasting. */
export function pageFormats({authoring = false, openLink = null} = {}) {
  return [
    TextColor, BlockColor, Code.extend({excludes: ''}),
    Underline.extend(authoring ? {} : {parseHTML: () => [], addKeyboardShortcuts: () => ({})}),
    Link.extend({
      inclusive: false,
      addAttributes() {return {href: {default: null, parseHTML: el => el.getAttribute('href')}};},
      parseHTML() {
        return !authoring ? [] : [{
          tag: 'a[href]:not([data-workspace-page-link])', getAttrs: el => safeLink(el.getAttribute('href')) ? null : false,
        }];
      },
      renderHTML({HTMLAttributes: {href, ...rest}}) {
        if (!safeLink(href)) return ['a', rest, 0];
        return ['a', {...rest, href, ...(!inside.test(href) && {target: '_blank', rel: 'noopener noreferrer nofollow'})}, 0];
      },
      ...(!authoring && {addPasteRules: () => []}),
      addProseMirrorPlugins() {
        return [...(this.parent?.() || []), new Plugin({props: {handleDOMEvents: {click: (view, event) => {
          const link = event.button === 0 && event.target.closest?.('a[href]:not([data-workspace-page-link])');
          if (!link || !view.dom.contains(link) || link.closest('[contenteditable="false"]') && view.editable) return false;
          const href = link.getAttribute('href'), place = inside.exec(href);
          if (!safeLink(href)) return false;
          event.preventDefault();
          // Words being selected are not a click on the link.
          if (!view.state.selection.empty) return true;
          if (place?.[1] === 'pages' && openLink && !event.metaKey && !event.ctrlKey) openLink(place[2], place[3] || null);
          else view.dom.ownerDocument.defaultView.open(href, '_blank', 'noopener');
          return true;
        }}}})];
      },
    }).configure({
      openOnClick: false, autolink: authoring, linkOnPaste: authoring, defaultProtocol: 'https',
      isAllowedUri: url => safeLink(url) || Boolean(linkFrom(url)),
    }),
  ];
}

/** The document as it is stored: a block without a color, an icon, a language, a width or a title says nothing about it. */
const unsaid = ['color', 'emoji', 'language', 'width', 'title'];
export function storedDocument(value) {
  const visit = node => {
    if (node.attrs && unsaid.some(name => node.attrs[name] === null)) {
      const attrs = Object.fromEntries(Object.entries(node.attrs).filter(([name, value]) => value !== null || !unsaid.includes(name)));
      node = {...node, attrs};
      if (!Object.keys(attrs).length) delete node.attrs;
    }
    return node.content ? {...node, content: node.content.map(visit)} : node;
  };
  return visit(value);
}
