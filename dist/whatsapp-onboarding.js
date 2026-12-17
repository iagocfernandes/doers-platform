const route = /^#onboarding\/whatsapp\/([a-z0-9-]{1,64})(?:\/([a-z0-9-]{1,64})\/([a-z0-9_-]{1,64}))?$/i;

export function whatsappOnboardingRoute(hash) {
  const matched = route.exec(hash);
  if (!matched) return null;
  const [, organizationId, agentId, profileId] = matched;
  return {organizationId, agentId: agentId || null, profileId: profileId || null};
}

export function whatsappOnboardingHash({organizationId, agentId, profileId}) {
  const root = `#onboarding/whatsapp/${organizationId}`;
  return agentId && profileId ? `${root}/${agentId}/${profileId}` : root;
}

export function shouldOfferWhatsAppOnboarding(snapshot, scope) {
  if (snapshot?.organization_id !== scope.organizationId || snapshot.agent_id !== scope.agentId ||
      snapshot.profile_id !== scope.profileId || snapshot.role !== 'owner' || snapshot.read_only !== false ||
      !Array.isArray(snapshot.integrations)) return false;
  const row = snapshot.integrations.find(item => item.id === 'whatsapp' && item.kind === 'channel');
  if (!row?.configured || row.state === 'connected' || row.active_session === true) return false;
  return ['connecting', 'qr_pending'].includes(row.state) ||
    row.can_connect === true && ['disconnected', 'expired', 'error'].includes(row.state);
}
