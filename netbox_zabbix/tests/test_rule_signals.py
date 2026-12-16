"""
Database-free tests for queuing rule jobs from signals.
"""
from functools import partial
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from dcim.models import Device, Interface
from netbox.context import current_request
from netbox_zabbix.jobs.common import get_request_user
from netbox_zabbix.models import ZabbixHost, ZabbixHostRule, ZabbixInterfaceRule, ZabbixRule, ZabbixServer
from netbox_zabbix.signals import rules as signals

USER = SimpleNamespace(is_authenticated=True)


class RequestUserTests(SimpleTestCase):

    def test_no_request(self):
        self.assertIsNone(get_request_user())

    def test_authenticated_user(self):
        token = current_request.set(SimpleNamespace(user=USER))
        try:
            self.assertIs(get_request_user(), USER)
        finally:
            current_request.reset(token)

    def test_anonymous_user(self):
        token = current_request.set(SimpleNamespace(user=SimpleNamespace(is_authenticated=False)))
        try:
            self.assertIsNone(get_request_user())
        finally:
            current_request.reset(token)


@mock.patch('netbox_zabbix.signals.rules.transaction.on_commit')
@mock.patch('netbox_zabbix.signals.rules.get_request_user', return_value=USER)
@mock.patch('netbox_zabbix.jobs.rules.ApplyZabbixRules.enqueue')
class QueueObjectTests(SimpleTestCase):

    def setUp(self):
        signals._local.batch = None
        self.connection = SimpleNamespace(in_atomic_block=True, run_on_commit=[])
        patcher = mock.patch('netbox_zabbix.signals.rules.transaction.get_connection', return_value=self.connection)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(setattr, signals._local, 'batch', None)

    def register(self, job):
        # Mirrors the callback Job.enqueue() registers to hand the job to the task queue on commit
        self.connection.run_on_commit.append((set(), partial(print, job=job), False))

    def fake_enqueue(self, **kwargs):
        job = object()
        self.register(job)
        return job

    def test_outside_transaction(self, enqueue, get_user, on_commit):
        self.connection.in_atomic_block = False
        signals.queue_object(1, 2)
        signals.queue_object(1, 3)
        self.assertEqual(enqueue.call_args_list, [
            mock.call(user=USER, objects=[[1, 2]]),
            mock.call(user=USER, objects=[[1, 3]]),
        ])
        on_commit.assert_not_called()

    def test_batches_within_transaction(self, enqueue, get_user, on_commit):
        enqueue.side_effect = self.fake_enqueue
        signals.queue_object(1, 2)
        signals.queue_object(1, 3)
        signals.queue_object(1, 2)
        enqueue.assert_called_once()
        self.assertEqual(enqueue.call_args.kwargs['objects'], [[1, 2], [1, 3]])
        self.assertIs(enqueue.call_args.kwargs['user'], USER)
        on_commit.assert_not_called()

    def test_new_job_once_committed_or_rolled_back(self, enqueue, get_user, on_commit):
        enqueue.side_effect = self.fake_enqueue
        signals.queue_object(1, 2)
        # Committing runs, and rolling back discards, the job's on-commit callback
        self.connection.run_on_commit.clear()
        signals.queue_object(1, 3)
        self.assertEqual(enqueue.call_count, 2)
        self.assertEqual(enqueue.call_args.kwargs['objects'], [[1, 3]])


@mock.patch('netbox_zabbix.signals.rules.transaction.on_commit')
@mock.patch('netbox_zabbix.signals.rules.get_request_user', return_value=USER)
class RuleSignalTests(SimpleTestCase):

    @mock.patch('netbox_zabbix.jobs.rules.ApplyZabbixRules.enqueue')
    def test_rule_saved(self, enqueue, get_user, on_commit):
        rule = ZabbixRule(pk=1)
        signals.handle_rule_saved(ZabbixRule, rule)
        enqueue.assert_called_once_with(instance=rule, user=USER)
        on_commit.assert_not_called()

    @mock.patch('netbox_zabbix.jobs.sync_push.ManualPushZabbixHosts.enqueue')
    @mock.patch('netbox_zabbix.jobs.rules.ApplyZabbixRulesMixin.retire_match', return_value={1})
    @mock.patch('netbox_zabbix.jobs.rules.ApplyZabbixRulesMixin.get_rule_matches', return_value=[mock.sentinel.m])
    def test_rule_deleted(self, get_rule_matches, retire_match, enqueue, get_user, on_commit):
        signals.handle_rule_deleted(ZabbixRule, ZabbixRule(pk=1))
        enqueue.assert_called_once_with(user=USER)
        on_commit.assert_not_called()

    @mock.patch('netbox_zabbix.jobs.rules.ApplyZabbixRules.enqueue')
    def test_host_rule_saved(self, enqueue, get_user, on_commit):
        rules = [ZabbixHostRule(pk=1), ZabbixInterfaceRule(pk=1)]
        for rule in rules:
            signals.handle_host_rule_saved(type(rule), rule)
            signals.handle_host_rule_saved(type(rule), rule, raw=True)
        self.assertEqual(enqueue.call_args_list, [mock.call(instance=rule, user=USER) for rule in rules])

    @mock.patch('netbox_zabbix.jobs.rules.ZabbixRuleEngine.retire_host')
    @mock.patch('netbox_zabbix.signals.rules.ZabbixHost.objects')
    def test_host_rule_deleted(self, host_objects, retire_host, get_user, on_commit):
        host = SimpleNamespace(pk=1)
        host_objects.filter.return_value = [host]
        rule = ZabbixHostRule(pk=3)
        signals.handle_host_rule_deleted(ZabbixHostRule, rule)
        host_objects.filter.assert_called_once_with(
            host_rule_matches__rule=rule, server__enabled=True, discovered=False,
        )
        retire_host.assert_called_once_with(host, exclude={3})

    @mock.patch('netbox_zabbix.jobs.rules.ZabbixRuleEngine.retire_host')
    def test_host_rule_deleted_with_server(self, retire_host, get_user, on_commit):
        signals.handle_host_rule_deleted(ZabbixHostRule, ZabbixHostRule(pk=3), origin=ZabbixServer(pk=1))
        retire_host.assert_not_called()

    @mock.patch('netbox_zabbix.jobs.sync_push.ManualPushZabbixHosts.enqueue')
    @mock.patch('netbox_zabbix.jobs.rules.ZabbixRuleEngine.retire_interface_rule')
    def test_interface_rule_deleted(self, retire, enqueue, get_user, on_commit):
        retire.return_value = set()
        signals.handle_interface_rule_deleted(ZabbixInterfaceRule, ZabbixInterfaceRule(pk=1))
        enqueue.assert_not_called()
        retire.return_value = {1}
        signals.handle_interface_rule_deleted(ZabbixInterfaceRule, ZabbixInterfaceRule(pk=1))
        enqueue.assert_called_once_with(user=USER)

    @mock.patch('netbox_zabbix.signals.rules.queue_object')
    def test_host_created_by_host_rule_not_queued(self, queue_object, get_user, on_commit):
        host = SimpleNamespace(assigned_object_type_id=5, assigned_object_id=1, _from_host_rule=True)
        signals.handle_host_saved(ZabbixHost, host, created=True)
        queue_object.assert_not_called()


class HasRulesTests(SimpleTestCase):

    def setUp(self):
        for path in ('ZabbixRule', 'ZabbixHostRule', 'ZabbixInterfaceRule'):
            patcher = mock.patch(f'netbox_zabbix.signals.rules.{path}.objects')
            setattr(self, path, patcher.start())
            getattr(self, path).filter.return_value.exists.return_value = False
            self.addCleanup(patcher.stop)
        patcher = mock.patch('netbox_zabbix.signals.rules._relevant_type_ids', return_value=(1,))
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch('netbox_zabbix.signals.rules.ContentType.objects')
        patcher.start().get_for_model.return_value.pk = 5
        self.addCleanup(patcher.stop)

    def test_no_rules(self):
        self.assertFalse(signals._has_rules(Device))

    def test_host_rule(self):
        self.ZabbixHostRule.filter.return_value.exists.return_value = True
        self.assertTrue(signals._has_rules(Device))
        self.ZabbixHostRule.filter.assert_called_with(enabled=True, server__enabled=True, object_type_id=5)

    def test_interface_rule(self):
        self.ZabbixInterfaceRule.filter.return_value.exists.return_value = True
        self.assertTrue(signals._has_rules(Device))

    def test_host_rules_ignored_for_unsupported_models(self):
        self.ZabbixHostRule.filter.return_value.exists.return_value = True
        self.assertFalse(signals._has_rules(Interface))
