from __future__ import annotations

async def _hmwa_first_contact_notes(self, source, history, turn_sidecar_notes, internal=False):
        """First-ever-message onboarding note + one-time 'no home channel' prompt (both only when
        the session has no history). Delivered on the user message (sidecar), NOT the ephemeral
        system prompt: present-on-turn-1/absent-on-turn-2 was a guaranteed prompt diff + rebuild."""
        from gateway.run import _gateway_config_home, _home_target_env_var, _load_gateway_config
        if history or internal:  # internal = plugin/system turn: no human made first contact
            return
        # LOCAL sessions (one-shot, chat -q, ACP, TUI attach) are the classic in-process CLI's
        # surfaces: it never appended this note, and mark_seen would rewrite config.yaml under
        # an ordinary launch that promises to leave the profile's files untouched.
        human_platform = bool(source.platform) and source.platform not in (Platform.LOCAL, Platform.WEBHOOK)
        if human_platform and source.chat_type == "dm" and not await self.async_session_store.has_any_sessions():
            # Same branch logic as the TUI (profile-build offer once when "ask", else plain intro);
            # first_contact_turn_note already falls back to the plain intro on error.
            from agent.onboarding import first_contact_turn_note
            note = first_contact_turn_note(
                _load_gateway_config(), _gateway_config_home() / "config.yaml",
                session_history_empty=True, install_has_prior_sessions=False,
            )
            if note:
                turn_sidecar_notes.append(note)

        # One-time prompt if no home channel is set (webhooks deliver to configured targets instead).
        if not human_platform:
            return
        platform_name = source.platform.value
        env_key = _home_target_env_var(platform_name)
        # Multiplex: the home channel may live only in the profile secret scope, not os.environ.
        home_env = ""
        if env_key:
            # A secondary with no home channel must not borrow the default profile's from
            # os.environ; only an UNSCOPED single-profile read may fall back to the process env.
            from agent.secret_scope import UnscopedSecretError, get_secret
            try:
                home_env = (get_secret(env_key) or "").strip()
            except UnscopedSecretError:
                home_env = (os.getenv(env_key) or "").strip()
            except Exception:
                logger.debug("Home-channel secret %s unreadable; treating it as unset", env_key, exc_info=True)
                home_env = ""
        # Also honor in-memory / yaml home_channel on this platform.
        with suppress(Exception):
            if not home_env and self.config.get_home_channel(source.platform):
                home_env = "set"
        # Secondary-profile platforms may only exist under that profile's config — re-read in scope.
        if not home_env:
            with suppress(Exception):
                from gateway.config import load_gateway_config as _lgc
                prof = (getattr(source, "profile", None) or "").strip()
                if prof and prof != "default" and _lgc().get_home_channel(source.platform):
                    home_env = "set"
        if not home_env:
            # Slack routes every command through the parent `/hermes`; bare `/sethome` would fail.
            sethome_cmd = "/hermes sethome" if source.platform == Platform.SLACK else "/sethome"
            await self._deliver_platform_notice(
                source, t("gateway.notify.no_home_channel", platform=platform_name.title(), sethome_cmd=sethome_cmd),
            )
