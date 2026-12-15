"""
Database-free tests for host/interface rule matching and the rule engine's comparisons.
"""
import importlib
from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from netaddr import IPNetwork

from ipam.models import IPAddress

from netbox_zabbix.choices import *
from netbox_zabbix.jobs.host_rules import (
    ApplyZabbixHostRulesMixin,
    desired_interface_values,
    desired_snmp_values,
    interface_differs,
    snmp_differs,
)
from netbox_zabbix.jobs.rules import ApplyZabbixRulesMixin
from netbox_zabbix.models import ZabbixHostInterface, ZabbixHostInterfaceSNMP, ZabbixHostRule, ZabbixInterfaceRule
from netbox_zabbix.models.zabbix.automation import ZabbixMatchRule, snmp_errors

migration = importlib.import_module('netbox_zabbix.migrations.0009_host_interface_rules')


class Engine(ApplyZabbixHostRulesMixin, ApplyZabbixRulesMixin):
    pass


def make_mixin():
    mixin = Engine()
    mixin.logger = mock.Mock()
    return mixin


def matches_conditions(rule, obj):
    return obj.tag in rule.conditions['tags']


class MatchRuleCleanTests(SimpleTestCase):

    def test_invalid_conditions_rejected(self):
        rule = ZabbixInterfaceRule(name='x', conditions={'foo': 'bar'})
        with (
            mock.patch('netbox.models.features.CustomFieldsMixin.clean'),
            self.assertRaises(ValidationError) as error,
        ):
            ZabbixMatchRule.clean(rule)
        self.assertIn('conditions', error.exception.message_dict)

    def test_host_rule_rank(self):
        low = ZabbixHostRule(name='b', weight=10)
        high = ZabbixHostRule(name='a', weight=20)
        self.assertLess(low.rank, high.rank)


class HostRuleMatchingTests(SimpleTestCase):

    def candidates(self, *objs):
        return mock.Mock(iterator=mock.Mock(return_value=list(objs)))

    def test_matches_group_by_object_and_skip_non_matching(self):
        first = SimpleNamespace(pk=1, tag='a')
        second = SimpleNamespace(pk=2, tag='b')
        rule_a = SimpleNamespace(object_type_id=5, conditions={'tags': ['a']})
        rule_ab = SimpleNamespace(object_type_id=5, conditions={'tags': ['a', 'b']})
        for rule in (rule_a, rule_ab):
            rule.get_candidates = mock.Mock(return_value=self.candidates(first, second))
        mixin = make_mixin()
        mixin.evaluate = matches_conditions
        matches = mixin.get_host_rule_matches([rule_a, rule_ab])
        self.assertEqual(matches[(5, 1)], (first, [rule_a, rule_ab]))
        self.assertEqual(matches[(5, 2)], (second, [rule_ab]))

    def test_rules_without_model_are_skipped(self):
        rule = SimpleNamespace(object_type_id=5, get_candidates=lambda: None)
        self.assertEqual(make_mixin().get_host_rule_matches([rule]), {})


class ServerHostRuleTests(SimpleTestCase):

    def host(self, key, host_rule_id=None, discovered=False):
        return SimpleNamespace(
            assigned_object_type_id=key[0], assigned_object_id=key[1], host_rule_id=host_rule_id,
            discovered=discovered, snapshot=mock.Mock(), delete=mock.Mock(), save=mock.Mock(),
        )

    def run_rules(self, rules, matches, hosts):
        mixin = make_mixin()
        mixin.get_host_rule_matches = mock.Mock(return_value=matches)
        mixin.create_host = mock.Mock(return_value=True)
        with (
            mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHostRule.objects') as rule_objects,
            mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects,
        ):
            rule_objects.filter.return_value.select_related.return_value = rules
            host_objects.filter.return_value = hosts
            created = mixin.apply_server_host_rules(server := object())
        return mixin, server, created

    def test_creates_host_from_lowest_ranked_rule(self):
        low = SimpleNamespace(pk=1, rank=(10, 'b', 1))
        high = SimpleNamespace(pk=2, rank=(20, 'a', 2))
        obj = object()
        mixin, server, created = self.run_rules([low, high], {(5, 1): (obj, [high, low])}, [])
        mixin.create_host.assert_called_once_with(server, obj, low)
        self.assertEqual(created, [[5, 1]])

    def test_deletes_hosts_no_longer_matching(self):
        rule = SimpleNamespace(pk=1, rank=(100, 'a', 1))
        stale = self.host((5, 1), host_rule_id=1)
        manual = self.host((5, 2))
        discovered = self.host((5, 3), host_rule_id=1, discovered=True)
        self.run_rules([rule], {}, [stale, manual, discovered])
        stale.delete.assert_called_once()
        manual.delete.assert_not_called()
        discovered.delete.assert_not_called()

    def test_reassigns_host_to_matching_rule(self):
        old = SimpleNamespace(pk=1, rank=(10, 'a', 1))
        new = SimpleNamespace(pk=2, rank=(20, 'b', 2))
        host = self.host((5, 1), host_rule_id=1)
        self.run_rules([old, new], {(5, 1): (object(), [new])}, [host])
        self.assertIs(host.host_rule, new)
        host.save.assert_called_once()


class ObjectHostRuleTests(SimpleTestCase):

    def host(self, server_id, host_rule_id=None, discovered=False):
        return SimpleNamespace(
            pk=server_id * 10, server_id=server_id, host_rule_id=host_rule_id, discovered=discovered,
            snapshot=mock.Mock(), delete=mock.Mock(), save=mock.Mock(),
        )

    def rule(self, pk, server_id, tags, obj):
        candidates = mock.Mock()
        candidates.filter.return_value.first.return_value = obj
        return SimpleNamespace(
            pk=pk, server_id=server_id, server=SimpleNamespace(pk=server_id), rank=(100, str(pk), pk),
            conditions={'tags': tags}, get_candidates=mock.Mock(return_value=candidates),
        )

    def run_rules(self, rules, hosts):
        mixin = make_mixin()
        mixin.evaluate = matches_conditions
        mixin.create_host = mock.Mock(side_effect=lambda server, obj, rule: SimpleNamespace(pk=99))
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects:
            host_objects.filter.return_value = hosts
            result = mixin.apply_host_rules_for_object(5, 1, rules)
        return mixin, result

    def test_creates_host_on_each_matching_server(self):
        obj = SimpleNamespace(pk=1, tag='a')
        first = self.rule(1, 1, ['a'], obj)
        second = self.rule(2, 2, ['a'], obj)
        other = self.rule(3, 3, ['b'], obj)
        existing = self.host(2, host_rule_id=2)
        mixin, (created, affected) = self.run_rules([first, second, other], [existing])
        mixin.create_host.assert_called_once_with(first.server, obj, first)
        self.assertTrue(created)
        self.assertEqual(affected, {99})

    def test_deletes_host_once_object_no_longer_matches(self):
        obj = SimpleNamespace(pk=1, tag='b')
        rule = self.rule(1, 1, ['a'], obj)
        stale = self.host(1, host_rule_id=1)
        manual = self.host(2)
        _, (created, _) = self.run_rules([rule], [stale, manual])
        self.assertFalse(created)
        stale.delete.assert_called_once()
        manual.delete.assert_not_called()

    def test_deletes_host_of_deleted_object(self):
        rule = self.rule(1, 1, ['a'], None)
        stale = self.host(1, host_rule_id=1)
        mixin, _ = self.run_rules([rule], [stale])
        mixin.create_host.assert_not_called()
        stale.delete.assert_called_once()

    def test_ignores_unsupported_object_types(self):
        mixin = make_mixin()
        mixin.apply_host_rules_for_object = mock.Mock()
        with mock.patch('netbox_zabbix.jobs.host_rules.ContentType.objects') as content_types:
            content_types.get_for_id.return_value.model_class.return_value = ZabbixHostRule
            self.assertEqual(mixin.apply_host_rules_for_objects([[5, 1]]), ([], set()))
        mixin.apply_host_rules_for_object.assert_not_called()


class SNMPErrorsTests(SimpleTestCase):

    def test_version_required(self):
        self.assertIn('snmp_version', snmp_errors({}, prefix='snmp_'))

    def test_v2_rejects_v3_fields(self):
        errors = snmp_errors({
            'version': ZabbixHostInterfaceSNMPVersionChoices.V2,
            'security_name': 'user',
        })
        self.assertIn('security_name', errors)

    def test_v3_auth_priv_requires_passphrases(self):
        errors = snmp_errors({
            'version': ZabbixHostInterfaceSNMPVersionChoices.V3,
            'security_level': ZabbixHostInterfaceSNMPSecurityChoices.AP,
        })
        self.assertTrue(errors)

    def test_valid_v2(self):
        self.assertEqual(snmp_errors({'version': ZabbixHostInterfaceSNMPVersionChoices.V2, 'community': 'x'}), {})


class InterfaceComparisonTests(SimpleTestCase):

    def setUp(self):
        self.ip = IPAddress(pk=1, address=IPNetwork('192.0.2.1/24'), dns_name='')

    def rule(self, **kwargs):
        defaults = {
            'type': ZabbixHostInterfaceTypeChoices.AGENT,
            'connection': ZabbixHostInterfaceConnectionChoices.IP,
            'port': '',
        }
        return ZabbixInterfaceRule(**{**defaults, **kwargs})

    def test_requires_primary_ip(self):
        obj = SimpleNamespace(primary_ip=None)
        self.assertIsNone(desired_interface_values(self.rule(), obj))

    def test_dns_connection_requires_dns_name(self):
        obj = SimpleNamespace(primary_ip=self.ip)
        rule = self.rule(connection=ZabbixHostInterfaceConnectionChoices.DNS)
        self.assertIsNone(desired_interface_values(rule, obj))

    def test_pulled_default_port_is_unchanged(self):
        values = desired_interface_values(self.rule(), SimpleNamespace(primary_ip=self.ip))
        interface = ZabbixHostInterface(
            type=ZabbixHostInterfaceTypeChoices.AGENT,
            connection=ZabbixHostInterfaceConnectionChoices.IP,
            ip=self.ip,
            dns=None,
            port='10050',
        )
        self.assertFalse(interface_differs(interface, values))
        interface.port = '10051'
        self.assertTrue(interface_differs(interface, values))

    def test_default_community_is_unchanged(self):
        rule = self.rule(
            type=ZabbixHostInterfaceTypeChoices.SNMP,
            snmp_version=ZabbixHostInterfaceSNMPVersionChoices.V2,
            snmp_bulk=True,
            snmp_community='',
        )
        values = desired_snmp_values(rule)
        self.assertEqual(values['community'], '{$SNMP_COMMUNITY}')
        snmp = ZabbixHostInterfaceSNMP(**values)
        snmp.context_name = ''
        self.assertFalse(snmp_differs(snmp, values))
        snmp.bulk = not snmp.bulk
        self.assertTrue(snmp_differs(snmp, values))


class InterfaceRuleTests(SimpleTestCase):

    def interface(self, rule_id, main=False):
        return SimpleNamespace(
            interface_rule_id=rule_id, type='agent', main=main,
            snapshot=mock.Mock(), delete=mock.Mock(), save=mock.Mock(),
        )

    def run_rules(self, rules, host, evaluate=lambda rule, obj: True):
        mixin = make_mixin()
        mixin.evaluate = mock.Mock(side_effect=evaluate)
        mixin.get_assigned_object = mock.Mock(return_value=object())
        mixin.apply_interface_rule = mock.Mock()
        with (
            mock.patch('netbox_zabbix.jobs.host_rules.ZabbixInterfaceRule.objects') as rule_objects,
            mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects,
        ):
            rule_objects.filter.return_value.select_related.return_value = rules
            host_objects.filter.return_value.filter.return_value.prefetch_related.return_value = [host]
            mixin.apply_interface_rules([object()])
        return mixin

    def make_host(self, *interfaces, server_id=1):
        return SimpleNamespace(
            pk=1,
            server_id=server_id,
            assigned_object_type_id=5,
            assigned_object_id=1,
            interfaces=SimpleNamespace(all=lambda: list(interfaces)),
        )

    def test_rules_limited_to_server_and_object_type(self):
        any_server = SimpleNamespace(pk=1, object_type_id=5, server_id=None)
        same_server = SimpleNamespace(pk=2, object_type_id=5, server_id=1)
        other_server = SimpleNamespace(pk=3, object_type_id=5, server_id=2)
        other_type = SimpleNamespace(pk=4, object_type_id=6, server_id=None)
        mixin = self.run_rules([any_server, same_server, other_server, other_type], self.make_host())
        applied = [call.args[2] for call in mixin.apply_interface_rule.call_args_list]
        self.assertEqual(applied, [any_server, same_server])

    def test_adjacent_obsolete_interfaces_are_all_retired(self):
        first = self.interface(1, main=True)
        second = self.interface(2)
        retained = self.interface(3)
        rules = [SimpleNamespace(pk=pk, object_type_id=5, server_id=None) for pk in (1, 2, 3)]
        self.run_rules(rules, self.make_host(first, second, retained), evaluate=lambda rule, obj: rule.pk == 3)
        first.delete.assert_called_once()
        second.delete.assert_called_once()
        retained.delete.assert_not_called()
        self.assertTrue(retained.main)

    def test_interfaces_retired_when_rule_limited_to_other_server(self):
        interface = self.interface(1, main=True)
        rules = [SimpleNamespace(pk=1, object_type_id=5, server_id=2)]
        mixin = self.run_rules(rules, self.make_host(interface))
        mixin.apply_interface_rule.assert_not_called()
        interface.delete.assert_called_once()


class FakeQuerySet:

    def __init__(self, *rows, model=None):
        self.rows = rows
        self.model = model

    def all(self):
        return self

    def exists(self):
        return bool(self.rows)

    def values_list(self, field, flat=False):
        return [getattr(row, field) for row in self.rows]


class CriteriaToConditionsTests(SimpleTestCase):

    def template(self, **selected):
        return SimpleNamespace(**{
            field: FakeQuerySet(*selected.get(field, ())) for field in migration.CRITERIA_FIELDS
        })

    def test_no_criteria(self):
        self.assertEqual(migration.criteria_to_conditions(mock.Mock(), self.template(), 'device'), (False, None))

    def test_sites_and_tags(self):
        template = self.template(
            sites=[SimpleNamespace(pk=3), SimpleNamespace(pk=1)],
            match_tags=[SimpleNamespace(slug='b'), SimpleNamespace(slug='a')],
        )
        populated, conditions = migration.criteria_to_conditions(mock.Mock(), template, 'virtualmachine')
        self.assertTrue(populated)
        self.assertEqual(conditions, {'and': [
            {'attr': 'site.id', 'op': 'in', 'value': [1, 3]},
            {'or': [
                {'attr': 'tags.slug', 'op': 'contains', 'value': 'a'},
                {'attr': 'tags.slug', 'op': 'contains', 'value': 'b'},
            ]},
        ]})

    def test_device_only_criteria_exclude_virtual_machines(self):
        template = self.template(device_types=[SimpleNamespace(pk=1)])
        self.assertEqual(migration.criteria_to_conditions(mock.Mock(), template, 'virtualmachine'), (True, None))
        _, conditions = migration.criteria_to_conditions(mock.Mock(), template, 'device')
        self.assertEqual(conditions, {'and': [{'attr': 'device_type.id', 'op': 'in', 'value': [1]}]})
