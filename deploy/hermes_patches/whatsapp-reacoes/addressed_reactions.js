import path from 'node:path';
import { readFile } from 'node:fs/promises';
import { normalizeWhatsAppId } from './bridge_helpers.js';
import { createOutboundIdTracker } from './outbound_ids.js';

// Explicit opt-in only; no env-wide/default reaction flag. Binding the policy
// to its profile home also makes a copied policy fail closed in another home.
// Schema: { version: 1, profileHome: <absolute HERMES_HOME>, groupIds: [<JID>] }
export function validateAddressedReactionPolicy(value, hermesHome) {
  if (typeof hermesHome !== 'string' || !path.isAbsolute(hermesHome)
      || !value || typeof value !== 'object' || Array.isArray(value)) return null;
  if (Object.keys(value).sort().join(',') !== 'groupIds,profileHome,version'
      || value.version !== 1 || value.profileHome !== hermesHome
      || !Array.isArray(value.groupIds) || value.groupIds.length > 64
      || !value.groupIds.every(id => typeof id === 'string' && /^\d+(?:-\d+)?@g\.us$/.test(id))
      || new Set(value.groupIds).size !== value.groupIds.length) return null;
  return value;
}

export async function loadAddressedReactionPolicy(hermesHome) {
  if (typeof hermesHome !== 'string' || !path.isAbsolute(hermesHome)) return null;
  try {
    const text = await readFile(path.join(hermesHome, 'whatsapp', 'addressed-reactions.json'), 'utf8');
    if (text.length > 16384) return null;
    return validateAddressedReactionPolicy(JSON.parse(text), hermesHome);
  } catch {
    return null; // absent, unreadable, malformed, wrong schema/profile: disabled
  }
}

const ENVELOPES = [
  'ephemeralMessage', 'viewOnceMessage', 'viewOnceMessageV2', 'viewOnceMessageV2Extension',
  'documentWithCaptionMessage', 'associatedChildMessage', 'deviceSentMessage',
];
const CONTROL_TYPES = new Set([
  'reactionMessage', 'encReactionMessage', 'protocolMessage', 'pollUpdateMessage',
  'keepInChatMessage', 'historySyncNotification', 'senderKeyDistributionMessage',
]);
const HUMAN_TYPES = new Set([
  'conversation', 'extendedTextMessage', 'imageMessage', 'videoMessage', 'audioMessage',
  'documentMessage', 'stickerMessage', 'locationMessage', 'liveLocationMessage',
  'contactMessage', 'contactsArrayMessage', 'pollCreationMessage', 'pollCreationMessageV2',
  'pollCreationMessageV3', 'buttonsResponseMessage', 'listResponseMessage',
  'templateButtonReplyMessage', 'interactiveResponseMessage',
]);

// Inspect only the transport envelope chain, never quotedMessage/contextInfo:
// a quoted reaction is not itself an inbound reaction, nor an addressing cue.
function isHumanContent(content, depth = 0) {
  if (!content || typeof content !== 'object' || depth > 12) return false;
  const keys = Object.keys(content);
  if (keys.some(key => CONTROL_TYPES.has(key))) return false;
  const envelopes = ENVELOPES.filter(key => content[key] != null);
  if (envelopes.length) {
    return envelopes.length === 1 && isHumanContent(content[envelopes[0]]?.message, depth + 1);
  }
  return keys.some(key => HUMAN_TYPES.has(key) && content[key] != null);
}

function personId(value) {
  if (typeof value !== 'string') return '';
  const id = normalizeWhatsAppId(value);
  return /^\d+@(s\.whatsapp\.net|lid)$/.test(id) ? id : '';
}

export function isAddressedHumanInbound({ msg, event, type } = {}) {
  const key = msg?.key;
  if (type !== 'notify' || key?.fromMe !== false || msg.messageStubType != null
      || typeof key.id !== 'string' || !key.id || !event?.isGroup
      || event.chatId !== key.remoteJid || event.messageId !== key.id
      || typeof key.remoteJid !== 'string' || !/^\d+(?:-\d+)?@g\.us$/.test(key.remoteJid)
      || event.fromOwner || event.mediaType === 'reaction' || event.nativeType === 'reactionMessage'
      || !isHumanContent(msg.message)) return false;
  const ids = new Set((Array.isArray(event.botIds) ? event.botIds : []).map(personId).filter(Boolean));
  const participant = personId(key.participant);
  if (!participant || !ids.size || ids.has(participant)
      || ids.has(personId(key.participantAlt))) return false;
  return (Array.isArray(event.mentionedIds) && event.mentionedIds.some(id => ids.has(personId(id))))
    || ids.has(personId(event.quotedParticipant));
}

// Best effort, fire-and-forget at the call site. Reserve the ID BEFORE any
// await/send, including ambiguous failures: never retry automatically. The FIFO
// dedupe is process-local and bounded; eviction/restart ends that guarantee.
// Pending work is bounded too, so a blocked sender cannot grow the send queue.
export function createAddressedReactor({
  hermesHome,
  send,
  readPolicy = () => loadAddressedReactionPolicy(hermesHome),
  isEcho = () => false,
  onError = () => {},
  maxIds = 1024,
  maxPending = 16,
}) {
  const seen = createOutboundIdTracker(maxIds);
  if (!Number.isInteger(maxPending) || maxPending < 1) throw new RangeError('Invalid maxPending');
  let pending = 0;
  function failed(error) {
    try { onError(error); } catch {} // diagnostics must not break intake either
    return false;
  }
  return function maybeReact(args) {
    try {
      if (!isAddressedHumanInbound(args) || isEcho(args.msg.key.id)) return Promise.resolve(false);
      const { msg, event } = args;
      const id = JSON.stringify([event.chatId, msg.key.id]);
      if (seen.has(id)) return Promise.resolve(false);
      seen.remember(id);
      if (pending >= maxPending) return Promise.resolve(false);
      pending += 1;
      return Promise.resolve().then(readPolicy).then(policy => {
        const valid = validateAddressedReactionPolicy(policy, hermesHome);
        if (!valid?.groupIds.includes(event.chatId)) return false;
        return Promise.resolve(send(event.chatId, { react: { text: '👀', key: { ...msg.key } } }))
          .then(() => true);
      }).catch(failed).finally(() => { pending -= 1; });
    } catch (error) {
      return Promise.resolve(failed(error));
    }
  };
}
