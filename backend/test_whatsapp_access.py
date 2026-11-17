import copy
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from uuid import uuid4

from backend.operations import BrokerError
from backend.whatsapp_access import AccessStore, initial_policy, jid, trigger_matches


class AccessStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'access.sqlite')
        self.scope = (str(uuid4()), str(uuid4()), 'default')
        self.actor, self.other_actor = str(uuid4()), str(uuid4())
        self.now = 1000.0
        self.store = AccessStore(self.database, self.scope, clock=lambda: self.now)
        self.person_jid, self.other_jid = '5511999990001@s.whatsapp.net', '5511999990002@s.whatsapp.net'
        self.person = self.store.observe('person', self.person_jid, 'Pessoa')
        self.other = self.store.observe('person', self.other_jid, 'Pessoa')
        self.group_jid, self.group2_jid = '120363123456789@g.us', '5511888880000-1234567890@g.us'
        self.group = self.store.observe('group', self.group_jid, 'Equipe')
        self.group2 = self.store.observe('group', self.group2_jid, 'Equipe')
        self.task, self.task2, self.created_task = str(uuid4()), str(uuid4()), str(uuid4())
        self.resources = {self.task, self.task2, self.created_task}
        self.connections = []

    def tearDown(self):
        for connection in self.connections:
            connection.db.close()
        self.store.db.close()
        self.temp.cleanup()

    def person_grant(self, role='operator', **changes):
        grant = dict(person_id=self.person, name='Pessoa', role=role, enabled=True,
                     resources=[self.task, self.task2] if role != 'visitor' else [],
                     can_create_tasks=role in ('operator', 'admin'), can_update_tasks=role in ('operator', 'admin'),
                     can_send=False, destinations=[])
        return dict(grant, **changes)

    def group_grant(self, identifier=None, **changes):
        grant = dict(group_id=identifier or self.group, alias='', enabled=True, trigger='mention',
                     scope='selected', resources=[self.task], react=False, typing=False, observe=False, send=False)
        return dict(grant, **changes)

    def policy(self, people=None, groups=None, **changes):
        return dict(initial_policy(), people=people or [], groups=groups or [], **changes)

    def save(self, policy, revision=None, key=None, actor=None):
        body = dict(revision=revision or str(self.store.state()[0]), idempotency_key=key or str(uuid4()), policy=policy)
        self.store.save(body, actor or self.actor, self.resources)
        return body

    def decision(self, group=False, person=None):
        return self.store.decide(person or self.person, self.group_jid if group else self.person_jid, group)

    def assert_code(self, expected, action):
        with self.assertRaises(BrokerError) as caught:
            action()
        self.assertEqual(caught.exception.code, expected)

    def test_defaults_public_observed_visitor_have_no_private_capabilities(self):
        context = self.decision()
        self.assertEqual(context['role'], 'visitor')
        self.assertEqual(context['resources'], [])
        self.assertEqual(context['capabilities'], [])
        self.assertEqual(context['destinations'], [])
        self.assertIsNone(self.decision(group=True))
        self.assertIsNone(self.store.decide(str(uuid4()), self.person_jid, False))

    def test_display_name_and_another_dm_cannot_impersonate_granted_person(self):
        self.save(self.policy(people=[self.person_grant('admin')]))
        other = self.store.decide(self.other, self.other_jid, False)
        self.assertEqual(other['role'], 'visitor')
        self.assertIsNone(self.store.decide(self.person, self.other_jid, False))

    def test_visitor_member_operator_and_admin_are_capability_templates(self):
        for role in ('visitor', 'member', 'operator', 'admin'):
            with self.subTest(role=role):
                self.save(self.policy(people=[self.person_grant(role)]))
                context = self.decision()
                if role == 'visitor':
                    self.assertEqual(context['capabilities'], [])
                elif role == 'member':
                    self.assertEqual(context['capabilities'], ['list_tasks', 'get_task'])
                else:
                    expected = {'list_tasks', 'get_task', 'create_task', 'update_task'}
                    if role == 'admin': expected |= {'list_people', 'set_person_access'}
                    self.assertEqual(set(context['capabilities']), expected)
        self.save(self.policy(people=[self.person_grant('admin', resources=[], can_create_tasks=False, can_update_tasks=False)]))
        self.assertEqual(self.decision()['capabilities'], ['list_people', 'set_person_access'])

    def test_group_and_person_resource_intersection_and_public_scope(self):
        self.save(self.policy(people=[self.person_grant()], groups=[self.group_grant()]))
        self.assertEqual(self.decision(group=True)['resources'], [self.task])
        _, policy = self.store.state()
        policy['groups'][0].update(scope='public', resources=[])
        self.save(policy)
        context = self.decision(group=True)
        self.assertEqual(context['resources'], [])
        self.assertNotIn('create_task', context['capabilities'])
        self.assertNotIn('update_task', context['capabilities'])

    def test_group_grant_does_not_grant_participant_privilege(self):
        self.save(self.policy(groups=[self.group_grant()]))
        context = self.decision(group=True)
        self.assertEqual(context['role'], 'visitor')
        self.assertEqual(context['resources'], [])
        self.assertEqual(context['capabilities'], [])

    def test_disabled_person_group_and_public_chat_fail_closed(self):
        for policy in (self.policy(enabled=False), self.policy(public_chat=False),
                       self.policy(people=[self.person_grant(enabled=False)])):
            self.save(policy)
            self.assertIsNone(self.decision())
        for group in (self.group_grant(enabled=False), self.group_grant(trigger='off')):
            self.save(self.policy(people=[self.person_grant()], groups=[group]))
            self.assertIsNone(self.decision(group=True))

    def test_rejects_unobserved_identity_and_unknown_resource_grants(self):
        policies = [self.policy(people=[self.person_grant(person_id=str(uuid4()))]),
                    self.policy(groups=[self.group_grant(identifier=str(uuid4()))]),
                    self.policy(people=[self.person_grant(resources=[str(uuid4())])]),
                    self.policy(groups=[self.group_grant(resources=[str(uuid4())])]),
                    self.policy(people=[self.person_grant(destinations=[str(uuid4())])])]
        for policy in policies:
            self.assert_code('invalid_change', lambda p=policy: self.save(p))
        self.assertEqual(self.store.state()[0], 1)

    def test_role_and_schema_validation_rejects_escalation_and_wrong_types(self):
        policies = [self.policy(people=[self.person_grant('visitor', resources=[self.task])]),
                    self.policy(people=[self.person_grant('member', can_create_tasks=True)]),
                    self.policy(people=[self.person_grant('member', can_update_tasks=True)]),
                    self.policy(people=[self.person_grant(role=['admin'])]),
                    self.policy(people=[self.person_grant(enabled=1)]),
                    self.policy(people=[self.person_grant(resources=[self.task, self.task])]),
                    self.policy(groups=[self.group_grant(trigger={})]),
                    self.policy(groups=[self.group_grant(scope='public', resources=[self.task])]),
                    self.policy(groups=[dict(self.group_grant(), raw_jid=self.group_jid)]),
                    dict(initial_policy(), schema_version=True), dict(initial_policy(), extra=True)]
        for policy in policies:
            with self.subTest(policy=policy):
                self.assert_code('invalid_change', lambda p=policy: self.save(p))

    def test_duplicate_grants_and_aliases_are_rejected(self):
        for policy in (self.policy(people=[self.person_grant(), self.person_grant()]),
                       self.policy(groups=[self.group_grant(), self.group_grant()])):
            self.assert_code('invalid_change', lambda p=policy: self.save(p))
        policy = self.policy(groups=[self.group_grant(alias=' Ops '), self.group_grant(self.group2, alias='oPS')])
        self.assert_code('policy_alias_conflict', lambda: self.save(policy))

    def test_destination_homonyms_require_explicit_authorized_alias_or_id(self):
        policy = self.policy(people=[self.person_grant(can_send=True, destinations=[self.group, self.group2])],
                             groups=[self.group_grant(alias='  Norte  ', send=True), self.group_grant(self.group2, alias='Sul', send=True)])
        original = copy.deepcopy(policy)
        self.save(policy)
        self.assertEqual(policy, original)
        context = self.decision()
        self.assert_code('policy_destination_ambiguous', lambda: self.store.target(context, 'Equipe'))
        self.assertEqual(self.store.target(context, 'norte'), self.group_jid)
        self.assertEqual(self.store.target(context, self.group2), self.group2_jid)

    def test_destination_resolution_filters_before_disambiguation(self):
        self.save(self.policy(people=[self.person_grant(can_send=True, destinations=[self.group])],
                  groups=[self.group_grant(send=True), self.group_grant(self.group2, send=True)]))
        self.assertEqual(self.store.target(self.decision(), 'Equipe'), self.group_jid)
        self.assert_code('policy_access_denied', lambda: self.store.target(self.decision(), self.group2))

    def test_destination_resource_closure_and_group_send_controls(self):
        self.save(self.policy(people=[self.person_grant(can_send=True, destinations=[self.group])],
                             groups=[self.group_grant(send=True)]))
        context = self.decision()
        self.assertEqual(self.store.target(context, 'Equipe', [self.task]), self.group_jid)
        self.assert_code('policy_access_denied', lambda: self.store.target(context, 'Equipe', [self.task2]))
        _, policy = self.store.state()
        policy['groups'][0]['send'] = False
        self.save(policy)
        self.assert_code('policy_access_denied', lambda: self.store.target(self.decision(), 'Equipe'))
        # This flag controls cross-destination requests, not normal group replies.
        group_context = self.decision(group=True)
        token = self.store.ticket(group_context, self.group_jid)
        self.assertTrue(self.store.authorize_ticket(token, self.group_jid))

    def test_save_is_hot_across_connections_and_revokes_old_context(self):
        peer = AccessStore(self.database, self.scope, clock=lambda: self.now)
        self.connections.append(peer)
        context = self.decision()
        self.save(self.policy(people=[self.person_grant()]))
        self.assertEqual(peer.state()[0], 2)
        self.assertIsNone(peer.current(context))
        self.assertIn('get_task', peer.decide(self.person, self.person_jid, False)['capabilities'])

    def test_revision_conflict_preserves_policy_tickets_and_audit(self):
        context = self.decision()
        ticket = self.store.ticket(context, self.person_jid)
        before = self.store.state()
        self.assert_code('policy_revision_conflict', lambda: self.save(self.policy(enabled=False), revision='8'))
        self.assertEqual(self.store.state(), before)
        self.assertTrue(self.store.authorize_ticket(ticket, self.person_jid))
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_audit').fetchone()[0], 0)

    def test_idempotency_is_scoped_to_actor_and_body(self):
        key = str(uuid4())
        body = self.save(initial_policy(), key=key)
        self.store.save(body, self.actor, self.resources)
        self.assertEqual(self.store.state()[0], 2)
        changed = copy.deepcopy(body)
        changed['policy']['enabled'] = False
        self.assert_code('idempotency_conflict', lambda: self.store.save(changed, self.actor, self.resources))
        self.save(initial_policy(), key=key, actor=self.other_actor)
        self.assertEqual(self.store.state()[0], 3)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_audit').fetchone()[0], 2)

    def test_policy_save_rolls_back_all_state_on_database_failure(self):
        context = self.decision()
        ticket = self.store.ticket(context, self.person_jid)
        self.store.db.execute("CREATE TRIGGER fail_audit BEFORE INSERT ON wa_audit BEGIN SELECT RAISE(ABORT, 'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save(self.policy(enabled=False))
        self.assertEqual(self.store.state()[0], 1)
        self.assertTrue(self.store.authorize_ticket(ticket, self.person_jid))
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_changes').fetchone()[0], 0)

    def test_tickets_are_bound_to_scope_destination_kind_expiry_and_epoch(self):
        context = self.decision()
        ticket = self.store.ticket(context, self.person_jid)
        self.assertTrue(self.store.authorize_ticket(ticket, self.person_jid))
        self.assertFalse(self.store.authorize_ticket(ticket, self.other_jid))
        self.assertFalse(self.store.authorize_ticket(ticket, self.person_jid, 'typing'))
        self.assertFalse(self.store.authorize_ticket('forged', self.person_jid))
        peer = AccessStore(self.database, (self.scope[0], str(uuid4()), 'default'), clock=lambda: self.now)
        self.connections.append(peer)
        self.assertFalse(peer.authorize_ticket(ticket, self.person_jid))
        self.now += 60
        self.assertFalse(self.store.authorize_ticket(ticket, self.person_jid))
        ticket = self.store.ticket(context, self.person_jid)
        self.save(initial_policy())
        self.assertFalse(self.store.authorize_ticket(ticket, self.person_jid))

    def test_cross_destination_ticket_rechecks_resource_closure(self):
        self.save(self.policy(people=[self.person_grant(can_send=True, destinations=[self.group])],
                             groups=[self.group_grant(send=True)]))
        context = self.decision()
        good = self.store.ticket(context, self.group_jid, resources=[self.task])
        bad = self.store.ticket(context, self.group_jid, resources=[self.task2])
        self.assertTrue(self.store.authorize_ticket(good, self.group_jid))
        self.assertFalse(self.store.authorize_ticket(bad, self.group_jid))

    def test_reaction_and_typing_are_independent_controls(self):
        self.save(self.policy(groups=[self.group_grant(react=True, typing=False)]))
        context = self.decision(group=True)
        reaction = self.store.ticket(context, self.group_jid, kind='reaction')
        typing = self.store.ticket(context, self.group_jid, kind='typing')
        message = self.store.ticket(context, self.group_jid)
        self.assertTrue(self.store.authorize_ticket(reaction, self.group_jid, 'reaction'))
        self.assertFalse(self.store.authorize_ticket(typing, self.group_jid, 'typing'))
        self.assertTrue(self.store.authorize_ticket(message, self.group_jid))

    def test_catalog_ticket_cannot_be_used_for_message(self):
        ticket = self.store.ticket(kind='catalog', catalog=True)
        self.assertTrue(self.store.authorize_ticket(ticket, '', 'catalog'))
        self.assertFalse(self.store.authorize_ticket(ticket, self.person_jid, 'message'))
        self.assert_code('invalid_change', lambda: self.store.ticket(catalog=True))
        self.assert_code('invalid_change', lambda: self.store.ticket(kind='catalog'))

    def test_malformed_current_context_cannot_bypass_type_or_identity_checks(self):
        context = self.decision()
        for invalid in (None, {}, dict(context, epoch=True), dict(context, is_group=0),
                        dict(context, person_id='not-id'), dict(context, chat_id=self.other_jid)):
            self.assertIsNone(self.store.current(invalid))

    def test_history_is_partitioned_and_new_epoch_starts_empty(self):
        context = self.decision()
        self.store.remember(context, 'Primeira', 'Resposta')
        self.assertEqual(self.store.history(context), [dict(role='user', content='Primeira'), dict(role='assistant', content='Resposta')])
        other = self.store.decide(self.other, self.other_jid, False)
        self.assertEqual(self.store.history(other), [])
        self.save(initial_policy())
        self.assertEqual(self.store.history(self.decision()), [])
        self.assert_code('policy_access_denied', lambda: self.store.history(context))

    def test_invalid_history_pair_does_not_write_partial_message(self):
        context = self.decision()
        self.assert_code('invalid_change', lambda: self.store.remember(context, 'Valid', 'x' * 12001))
        self.assertEqual(self.store.history(context), [])

    def test_created_task_grants_do_not_survive_revocation_epoch(self):
        self.save(self.policy(people=[self.person_grant(resources=[])]))
        context = self.decision()
        self.store.created(context, self.created_task)
        self.assertEqual(self.decision()['resources'], [self.created_task])
        self.save(self.policy(people=[self.person_grant(resources=[])]))
        self.assertEqual(self.decision()['resources'], [])
        self.assert_code('policy_access_denied', lambda: self.store.created(context, self.task))

    def test_created_resources_are_bound_to_person_and_group(self):
        self.save(self.policy(people=[self.person_grant(resources=[])], groups=[self.group_grant(resources=[])]))
        context = self.decision(group=True)
        self.store.created(context, self.created_task)
        self.assertEqual(self.decision(group=True)['resources'], [self.created_task])
        self.assertEqual(self.decision()['resources'], [])

    def test_authorized_mutation_holds_save_until_effect_has_finished(self):
        self.save(self.policy(people=[self.person_grant()]))
        context = self.decision()
        started, finished, errors = threading.Event(), threading.Event(), []
        def save_revocation():
            started.set()
            try:
                self.save(self.policy(enabled=False))
            except Exception as exc:
                errors.append(exc)
            finally:
                finished.set()
        with self.store.authorized(context, 'update_task', self.task):
            worker = threading.Thread(target=save_revocation)
            worker.start()
            self.assertTrue(started.wait(1))
            self.assertFalse(finished.wait(0.05))
            self.assertIsNotNone(self.store.current(context))
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(errors)
        self.assertTrue(finished.is_set())
        self.assertIsNone(self.store.current(context))

    def test_same_idempotency_key_in_different_agent_scope_is_independent(self):
        peer = AccessStore(self.database, (self.scope[0], str(uuid4()), 'default'), clock=lambda: self.now)
        self.connections.append(peer)
        body = self.save(initial_policy())
        peer.save(body, self.actor, set())
        self.assertEqual(self.store.state()[0], 2)
        self.assertEqual(peer.state()[0], 2)

    def test_schema_bounds_and_directory_kind_are_enforced(self):
        for policy in (dict(initial_policy(), people=[self.person_grant()] * 501),
                       dict(initial_policy(), groups=[self.group_grant()] * 201),
                       self.policy(people=[self.person_grant(resources=[str(uuid4()) for _ in range(101)])]),
                       self.policy(groups=[self.group_grant(alias='x' * 81)])):
            self.assert_code('invalid_change', lambda p=policy: self.save(p))
        self.assert_code('invalid_change', lambda: self.store.observe('admin', self.person_jid))

    def test_history_preserves_private_resource_provenance_across_turns(self):
        self.save(self.policy(people=[self.person_grant(can_send=True, destinations=[self.group])],
                             groups=[self.group_grant(scope='public', resources=[], send=True)]))
        previous = self.decision()
        previous['resources_used'] = {self.task}
        self.store.remember(previous, 'Leia a tarefa', 'Conteúdo privado da tarefa')
        current = self.decision()
        current['resources_used'] = set()
        messages = self.store.history(current)
        self.assertEqual(messages[-1]['content'], 'Conteúdo privado da tarefa')
        self.assertEqual(current['resources_used'], {self.task})
        self.assertNotIn('resources', messages[-1])
        self.assert_code('policy_access_denied', lambda: self.store.target(current, self.group, current['resources_used']))
        token = self.store.ticket(current, self.group_jid, resources=current['resources_used'])
        self.assertFalse(self.store.authorize_ticket(token, self.group_jid))
        # Even a caller omitting the explicit resources argument cannot drop
        # the accumulated provenance while issuing an outbound ticket.
        token = self.store.ticket(current, self.group_jid)
        self.assertFalse(self.store.authorize_ticket(token, self.group_jid))

    def test_history_refuses_resource_provenance_outside_current_grant(self):
        context = self.decision()
        context['resources_used'] = {self.task}
        self.assert_code('policy_access_denied', lambda: self.store.remember(context, 'Pedido', 'Resposta'))
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_history').fetchone()[0], 0)

    def test_history_taint_is_partitioned_by_person_chat_and_epoch(self):
        self.save(self.policy(people=[self.person_grant()], groups=[self.group_grant()]))
        context = self.decision()
        context['resources_used'] = {self.task2}
        self.store.remember(context, 'Leia', 'Resposta privada')
        group = self.decision(group=True)
        self.store.history(group)
        self.assertEqual(group['resources_used'], set())
        self.save(self.policy(people=[self.person_grant()], groups=[self.group_grant()]))
        fresh = self.decision()
        self.assertEqual(self.store.history(fresh), [])
        self.assertEqual(fresh['resources_used'], set())

    def admin_setup(self, **changes):
        grant = self.person_grant('admin', resources=[self.task], can_send=True, destinations=[self.group], **changes)
        self.save(self.policy(people=[grant], groups=[self.group_grant(send=True)]))
        return dict(self.decision(), admin_mode=True, resources_used=set(), privacy={'dm_only': True})

    def delegated_change(self, **changes):
        target = self.person_grant('member', person_id=self.other, resources=[self.task])
        target.pop('name')
        target.update(changes)
        return target

    def delegate(self, context, change):
        return self.store.delegate(context, change, str(uuid4()), self.resources)

    def test_admin_delegation_is_real_dm_only_and_attributed(self):
        context = self.admin_setup()
        ticket = self.store.ticket(context, self.person_jid)
        group_context = self.decision(group=True)
        self.assertNotIn('set_person_access', group_context['capabilities'])
        self.assert_code('policy_access_denied', lambda: self.delegate(group_context, self.delegated_change()))
        fresh = self.delegate(context, self.delegated_change())
        self.assertEqual(fresh['epoch'], context['epoch'] + 1)
        target = self.store.decide(self.other, self.other_jid, False)
        self.assertEqual(target['role'], 'member')
        self.assertEqual(target['resources'], [self.task])
        self.assertIsNone(self.store.current(context))
        self.assertFalse(self.store.authorize_ticket(ticket, self.person_jid))
        self.assertEqual(self.store.db.execute('SELECT actor FROM wa_audit ORDER BY rowid DESC LIMIT 1').fetchone()[0], self.person)

    def test_admin_cannot_edit_self_other_admin_or_unobserved_person(self):
        context = self.admin_setup()
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change(person_id=self.person)))
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change(person_id=str(uuid4()))))
        _, policy = self.store.state()
        policy['people'].append(self.person_grant('admin', person_id=self.other, resources=[]))
        self.save(policy)
        context = dict(self.decision(), admin_mode=True, resources_used=set())
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change()))
        self.assertEqual(self.store.manageable_people(context), [])

    def test_admin_cannot_expand_resource_destination_action_or_role(self):
        context = self.admin_setup()
        for change in (self.delegated_change(resources=[self.task2]),
                       self.delegated_change(destinations=[self.group2]),
                       self.delegated_change(role='admin')):
            with self.assertRaises(BrokerError): self.delegate(context, change)
        _, policy = self.store.state()
        policy['people'][0]['can_create_tasks'] = False
        self.save(policy)
        context = dict(self.decision(), admin_mode=True, resources_used=set())
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change(role='operator', can_create_tasks=True)))
        self.assertEqual(self.store.decide(self.other, self.other_jid, False)['role'], 'visitor')

    def test_admin_cannot_modify_existing_target_outside_delegation(self):
        context = self.admin_setup()
        _, policy = self.store.state()
        policy['people'].append(self.person_grant('member', person_id=self.other, resources=[self.task2]))
        self.save(policy)
        context = dict(self.decision(), admin_mode=True, resources_used=set())
        self.assertEqual(self.store.manageable_people(context), [])
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change(resources=[], enabled=False)))

    def test_admin_listing_only_exposes_manageable_person_metadata(self):
        context = self.admin_setup()
        result = self.store.manageable_people(context)
        self.assertEqual(result, [dict(person_id=self.other, name='Pessoa', role='visitor', enabled=True)])
        self.assertNotIn(self.other_jid, str(result))
        self.assertNotIn(self.task, str(result))

    def test_admin_cannot_delegate_automatic_created_grant_that_expires_on_save(self):
        context = self.admin_setup()
        self.store.created(context, self.created_task)
        self.assertIn(self.created_task, self.store.current(context)['resources'])
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change(resources=[self.created_task])))

    def test_admin_revocation_is_rechecked_before_delegating(self):
        context = self.admin_setup()
        _, policy = self.store.state()
        policy['people'][0]['enabled'] = False
        self.save(policy)
        epoch = self.store.state()[0]
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change()))
        self.assertEqual(self.store.state()[0], epoch)

    def test_admin_tools_require_clean_explicit_mode_even_with_admin_role(self):
        context = self.admin_setup()
        context['admin_mode'] = False
        self.assert_code('policy_access_denied', lambda: self.store.manageable_people(context))
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change()))
        context['admin_mode'] = True
        context['resources_used'].add(self.task)
        self.assert_code('policy_access_denied', lambda: self.delegate(context, self.delegated_change()))

    def test_task_write_flow_rejects_private_to_broad_but_allows_same_audiences(self):
        person = self.person_grant(resources=[self.task, self.task2])
        other = self.person_grant('member', person_id=self.other, resources=[self.task2])
        self.save(self.policy(people=[person, other]))
        context = self.decision()
        context['resources_used'] = {self.task}
        self.assert_code('policy_information_flow_denied', lambda: self.store.write_flow(context, self.task2))
        context['resources_used'] = {self.task, self.task2}
        self.store.write_flow(context, self.task)
        self.assert_code('policy_information_flow_denied', lambda: self.store.write_flow(context, self.task2))
        other['resources'] = [self.task, self.task2]
        self.save(self.policy(people=[person, other]))
        context = self.decision()
        context['resources_used'] = {self.task, self.task2}
        self.store.write_flow(context, self.task2)

    def test_task_flow_includes_group_and_created_task_audiences(self):
        self.save(self.policy(people=[self.person_grant(resources=[self.task, self.task2])],
                             groups=[self.group_grant(resources=[self.task2])]))
        context = self.decision()
        context['resources_used'] = {self.task}
        self.assert_code('policy_information_flow_denied', lambda: self.store.write_flow(context, self.task2))
        # DM-created tasks initially belong only to this WhatsApp person.
        self.store.write_flow(context)
        self.store.created(context, self.created_task)
        context['resources_used'] = {self.created_task}
        self.store.write_flow(context, self.task)
        self.assert_code('policy_information_flow_denied', lambda: self.store.write_flow(context, self.task2))
        # A group-created task inherits that destination's effective audience.
        group = self.decision(group=True)
        group['resources_used'] = {self.task2}
        self.store.write_flow(group)
        another = str(uuid4())
        self.store.created(group, another)
        group['resources_used'] = {another}
        self.store.write_flow(group, self.task2)

    def test_dm_directory_privacy_blocks_work_cross_destination_and_history(self):
        context = self.admin_setup()
        self.store.manageable_people(context)
        self.assertTrue(self.store.dm_only(context))
        context['admin_mode'] = False  # Privacy survives even an accidental caller-mode change.
        self.assert_code('policy_access_denied', lambda: self.store.write_flow(context, self.task))
        self.assert_code('policy_access_denied', lambda: self.store.write_flow(context))
        self.assert_code('policy_access_denied', lambda: self.store.target(context, self.group))
        self.assert_code('policy_access_denied', lambda: self.store.ticket(context, self.group_jid))
        self.assert_code('policy_access_denied', lambda: self.store.remember(context, 'Listar', 'Diretório privado'))
        self.assert_code('policy_access_denied', lambda: self.store.history(context))
        token = self.store.ticket(context, self.person_jid)
        self.assertTrue(self.store.authorize_ticket(token, self.person_jid))
        self.assertFalse(self.store.authorize_ticket(token, self.group_jid))


class WhatsAppIdentityAndTriggerTests(unittest.TestCase):
    def test_phone_device_lid_and_legacy_group_normalization(self):
        self.assertEqual(jid('5511999990001:42@s.whatsapp.net', False), '5511999990001@s.whatsapp.net')
        self.assertEqual(jid('12345678901234@lid', False), '12345678901234@lid')
        self.assertEqual(jid('5511999990001-1234567890@g.us', True), '5511999990001-1234567890@g.us')
        for value in ('x@g.us', '1234:1@g.us', '1234-5678@lid', '1234@s.whatsapp.net.attacker', '1234@broadcast'):
            with self.assertRaises(BrokerError):
                jid(value)

    def test_exact_mention_does_not_accept_body_number_slash_or_reply(self):
        event = dict(bot_ids=['5511999990001@s.whatsapp.net'], mentioned_ids=[], reply_to_bot=True,
                     text='/command @5511999990001')
        self.assertFalse(trigger_matches('mention', event))
        self.assertTrue(trigger_matches('either', event))
        self.assertFalse(trigger_matches('both', event))
        event['mentioned_ids'] = ['5511999990001:3@s.whatsapp.net']
        self.assertTrue(trigger_matches('mention', event))
        self.assertTrue(trigger_matches('both', event))
        self.assertTrue(trigger_matches('all', event))
        self.assertFalse(trigger_matches('observe', event))
        self.assertFalse(trigger_matches('off', event))


if __name__ == '__main__':
    unittest.main()
