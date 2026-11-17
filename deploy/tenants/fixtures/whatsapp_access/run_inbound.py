from __future__ import annotations
class NativeIngress:
    async def _hm_admit_event(
        self, event: MessageEvent
    ) -> Optional[tuple[MessageEvent, SessionSource, bool]]:
        """Ingress gates for ``_handle_message``; None when dropped, else ``(event, source, is_internal)``
        (the ``pre_gateway_dispatch`` hook may have rewritten ``event``)."""
        from gateway.run import _is_slack_ignored_channel
        source = event.source
        # getattr(self, ...) throughout: bare test runners build GatewayRunner via object.__new__.
        _config = getattr(self, "config", None)

        # 🔴 Cross-session leak guard: this per-message task was create_task()'d with a copy of the
        # spawning context, which may carry ANOTHER message's HERMES_SESSION_* ContextVars; until
        # _set_session_env binds ours a subprocess would read the foreign identity. Reset to _UNSET.
        try:
            from gateway.session_context import reset_session_vars
            reset_session_vars()
        except Exception:
            logger.debug("reset_session_vars failed at handler entry", exc_info=True)

        # Identity FIRST. Most adapters canonicalize at their own ingress; internal/voice paths
        # construct SessionSource directly, so this is the shared fail-closed gate. Strict boolean
        # marker: require the literal True so duck-typed test/internal sources with dynamic
        # attributes are not mistaken for a rejection.
        if getattr(_config, "multiplex_profiles", False):
            self._canonicalize(source)
        if getattr(source, "profile_route_rejected", False) is True:
            from gateway.parked_route_refusal import drop_rejected_route
            _intake = None
            with suppress(Exception):
                _intake = self._intake_adapter_for(source)
            drop_rejected_route(_intake, source)  # a parked target is also refused to the sender
            return None

        is_internal = bool(getattr(event, "internal", False))  # e.g. background-process notifications

        # Ignored-channel guard runs FIRST — before startup-restore queueing, plugin hooks, auth,
        # and session setup — so an ignored channel can never reach pairing/auth/session state.
        _chat_id = getattr(source, "chat_id", None)
        if not is_internal and getattr(source, "platform", None) == Platform.SLACK:
            # The routed adapter's extra carries a secondary profile's own list; ``_config`` is the default's.
            _slack_adapter = None
            with suppress(Exception):
                _slack_adapter = self._intake_adapter_for(source)
        if (
            # See #51899.
            not is_internal
            and getattr(source, "platform", None) == Platform.SLACK
            and _is_slack_ignored_channel(_config, _chat_id, _slack_adapter)
        ):
            logger.info("Dropping Slack message from configured ignored channel %s", _chat_id)
            return None

        # An admission the authority is executing is already ordered by its durable FIFO; parking it
        # here would settle the row with no turn and replay the input outside it (GW-2).
        from gateway.session_ingress import executing_admission
        if (
            getattr(self, "_startup_restore_in_progress", False)
            and not is_internal
            and not getattr(event, "_hermes_startup_restore_replay", False)
            and not executing_admission.get()
        ):
            self._queue_startup_restore_event(event)
            return None

        if is_internal:
            return event, source, True
        if getattr(event, "_fifo_only", False):  # a slash command's queued turn: its command passed ingress
            return event, source, False

        return event, source, False
