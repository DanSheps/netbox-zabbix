"""
Database-free tests for host/interface rule matching and the rule engine's comparisons.
"""
import importlib
from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from netaddr import IPNetwork

from dcim.models import VirtualChassis
from ipam.models import IPAddress

from netbox_zabbix.choices import *
from netbox_zabbix.jobs.host_rules import (
    ApplyZabbixHostRulesMixin,
    desired_interface_values,
    desired_snmp_values,
    get_primary_ip,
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


class SingleHostRuleTests(SimpleTestCase):

    def test_create_host_applies_interface_rules(self):
        mixin = make_mixin()
        mixin.apply_interface_rules = mock.Mock(side_effect=[set(), Exception('boom')])
        host_rule = SimpleNamespace(proxy=None, proxy_group=None)
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost') as host_model:
            host_model.return_value.pk = 4
            host = mixin.create_host(object(), object(), host_rule)
            host.save.assert_called_once()
            host_model.objects.filter.assert_called_once_with(pk=4)
            mixin.apply_interface_rules.assert_called_once_with(hosts=host_model.objects.filter.return_value)
            # A failure to apply interface rules does not prevent the host from being created
            self.assertIs(mixin.create_host(object(), object(), host_rule), host)
        mixin.logger.error.assert_called_once()

    def host(self, object_id, server_id=1):
        return SimpleNamespace(
            pk=object_id * 10, server_id=server_id, assigned_object_type_id=5, assigned_object_id=object_id,
            discovered=False,
        )

    def run_rule(self, rule, objs, own_hosts, existing_ids):
        mixin = make_mixin()
        mixin.evaluate = matches_conditions
        mixin.create_host = mock.Mock(side_effect=lambda server, obj, rule: SimpleNamespace(pk=obj.pk * 100))
        mixin.retire_host = mock.Mock()
        rule.get_candidates = mock.Mock(return_value=mock.Mock(iterator=mock.Mock(return_value=objs)))
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects:
            host_objects.filter.side_effect = [
                own_hosts, mock.Mock(values_list=mock.Mock(return_value=existing_ids)),
            ]
            result = mixin.apply_host_rule(rule)
        return mixin, result

    def rule(self, enabled=True):
        return SimpleNamespace(
            pk=7, enabled=enabled, server=SimpleNamespace(enabled=True), server_id=1, object_type_id=5,
            conditions={'tags': ['a']},
        )

    def test_creates_hosts_and_retires_non_matching(self):
        rule = self.rule()
        new, existing, stale = (SimpleNamespace(pk=pk, tag=tag) for pk, tag in ((1, 'a'), (2, 'a'), (3, 'b')))
        kept_host, stale_host = self.host(2), self.host(3)
        mixin, (created, affected) = self.run_rule(rule, [new, existing, stale], [kept_host, stale_host], [2, 3])
        mixin.create_host.assert_called_once_with(rule.server, new, rule)
        self.assertEqual(created, [[5, 1]])
        self.assertEqual(affected, {100})
        mixin.retire_host.assert_called_once_with(stale_host, exclude={7})

    def test_disabled_rule_retires_all_its_hosts(self):
        rule = self.rule(enabled=False)
        hosts = [self.host(1), self.host(2)]
        mixin = make_mixin()
        mixin.retire_host = mock.Mock()
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects:
            host_objects.filter.return_value = hosts
            self.assertEqual(mixin.apply_host_rule(rule), ([], set()))
        self.assertEqual(mixin.retire_host.call_args_list, [mock.call(h, exclude={7}) for h in hosts])

    def run_retire(self, others, obj):
        mixin = make_mixin()
        mixin.evaluate = matches_conditions
        mixin.reconcile_host = mock.Mock()
        mixin.delete_host = mock.Mock()
        for other in others:
            other.get_candidates = mock.Mock()
            other.get_candidates.return_value.filter.return_value.first.return_value = obj
        host = self.host(1)
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHostRule.objects') as rule_objects:
            rule_objects.filter.return_value.exclude.return_value.select_related.return_value = others
            mixin.retire_host(host, exclude={7})
        return mixin, host

    def test_retire_hands_host_over_to_matching_rule(self):
        low = SimpleNamespace(pk=1, rank=(10, 'a', 1), conditions={'tags': ['b']})
        high = SimpleNamespace(pk=2, rank=(20, 'b', 2), conditions={'tags': ['a']})
        mixin, host = self.run_retire([high, low], SimpleNamespace(pk=1, tag='a'))
        mixin.reconcile_host.assert_called_once_with(host, [high])
        mixin.delete_host.assert_not_called()

    def test_retire_deletes_host_without_matching_rule(self):
        other = SimpleNamespace(pk=1, rank=(10, 'a', 1), conditions={'tags': ['b']})
        mixin, host = self.run_retire([other], SimpleNamespace(pk=1, tag='a'))
        mixin.reconcile_host.assert_not_called()
        mixin.delete_host.assert_called_once_with(host)


class SingleInterfaceRuleTests(SimpleTestCase):

    def interface(self, rule_id):
        return SimpleNamespace(
            interface_rule_id=rule_id, type='agent', main=False,
            snapshot=mock.Mock(), delete=mock.Mock(), save=mock.Mock(),
        )

    def host(self, *interfaces, server_id=1, object_type_id=5):
        return SimpleNamespace(
            pk=server_id, server_id=server_id, assigned_object_type_id=object_type_id, assigned_object_id=1,
            discovered=False, interfaces=SimpleNamespace(all=lambda: list(interfaces)),
        )

    def run_rule(self, rule, hosts, evaluate=lambda rule, obj: True):
        mixin = make_mixin()
        mixin.evaluate = mock.Mock(side_effect=evaluate)
        mixin.get_assigned_object = mock.Mock(return_value=object())
        mixin.apply_interface_rule = mock.Mock(return_value=True)
        with mock.patch('netbox_zabbix.jobs.host_rules.ZabbixHost.objects') as host_objects:
            (
                host_objects.filter.return_value.filter.return_value.distinct.return_value
                .prefetch_related.return_value
            ) = hosts
            affected = mixin.apply_single_interface_rule(rule)
        return mixin, affected

    def test_applies_to_matching_hosts_and_retires_elsewhere(self):
        rule = SimpleNamespace(pk=3, enabled=True, object_type_id=5, server_id=1)
        matching = self.host()
        other_server = self.host(stale := self.interface(3), server_id=2)
        mixin, affected = self.run_rule(rule, [matching, other_server])
        mixin.apply_interface_rule.assert_called_once()
        self.assertIs(mixin.apply_interface_rule.call_args.args[0], matching)
        stale.delete.assert_called_once()
        self.assertEqual(affected, {1, 2})

    def test_disabled_rule_retires_its_interfaces(self):
        rule = SimpleNamespace(pk=3, enabled=False, object_type_id=5, server_id=None)
        own, manual = self.interface(3), self.interface(None)
        mixin, affected = self.run_rule(rule, [self.host(own, manual)])
        mixin.apply_interface_rule.assert_not_called()
        own.delete.assert_called_once()
        manual.delete.assert_not_called()
        self.assertEqual(affected, {1})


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

    def test_virtual_chassis_uses_master_primary_ip(self):
        master = SimpleNamespace(primary_ip=self.ip)
        with mock.patch.object(VirtualChassis, 'master', None):
            chassis = VirtualChassis(pk=1, name='vc')
            chassis.master = master
            self.assertIs(get_primary_ip(chassis), self.ip)
            self.assertEqual(desired_interface_values(self.rule(), chassis)['ip'], self.ip)
            chassis.master = None
            self.assertIsNone(desired_interface_values(self.rule(), chassis))

    def test_other_objects_use_primary_ip(self):
        self.assertIs(get_primary_ip(SimpleNamespace(primary_ip=self.ip)), self.ip)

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
            rule_match=SimpleNamespace(rule_id=rule_id) if rule_id is not None else None,
            type='agent', main=main,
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
            discovered=False,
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
