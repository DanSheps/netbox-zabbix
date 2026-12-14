"""
Database-free tests for host/interface template matching and the template engine's comparisons.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from netaddr import IPNetwork

from ipam.models import IPAddress

from netbox_zabbix.choices import *
from netbox_zabbix.jobs.templates import (
    ApplyZabbixTemplatesMixin,
    desired_interface_values,
    desired_snmp_values,
    interface_differs,
    snmp_differs,
)
from netbox_zabbix.models import ZabbixHostInterface, ZabbixHostInterfaceSNMP, ZabbixInterfaceTemplate
from netbox_zabbix.models.zabbix.automation import build_match_filter, snmp_errors


class FakeNode:
    """Stands in for a nested (ltree) group such as a Region."""

    def __init__(self, *descendants):
        self.descendants = descendants

    def get_descendants(self, include_self=False):
        return [self, *self.descendants] if include_self else list(self.descendants)


def q_children(q):
    return {child[0]: child[1] for child in q.children} if q.connector == 'AND' else None


class BuildMatchFilterTests(SimpleTestCase):

    def test_no_criteria_matches_nothing(self):
        self.assertIsNone(build_match_filter({}, 'device'))
        self.assertIsNone(build_match_filter({'sites': []}, 'device'))

    def test_criteria_are_anded(self):
        site, tenant = object(), object()
        q = build_match_filter({'sites': [site], 'tenants': [tenant]}, 'device')
        children = q_children(q)
        self.assertEqual(children['site__in'], [site])
        self.assertEqual(children['tenant__in'], [tenant])

    def test_nested_criteria_include_descendants(self):
        child = FakeNode()
        region = FakeNode(child)
        q = build_match_filter({'regions': [region]}, 'device')
        (lookup, value), = q.children
        self.assertEqual(lookup, 'site__region__in')
        self.assertEqual(value, [region, child])

    def test_device_only_criteria_exclude_virtual_machines(self):
        self.assertIsNone(build_match_filter({'device_types': [object()]}, 'virtualmachine'))
        self.assertIsNone(build_match_filter({'locations': [FakeNode()]}, 'virtualmachine'))
        self.assertIsNotNone(build_match_filter({'device_types': [object()]}, 'device'))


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

    def template(self, **kwargs):
        defaults = {
            'type': ZabbixHostInterfaceTypeChoices.AGENT,
            'connection': ZabbixHostInterfaceConnectionChoices.IP,
            'port': '',
        }
        return ZabbixInterfaceTemplate(**{**defaults, **kwargs})

    def test_requires_primary_ip(self):
        obj = SimpleNamespace(primary_ip=None)
        self.assertIsNone(desired_interface_values(self.template(), obj))

    def test_dns_connection_requires_dns_name(self):
        obj = SimpleNamespace(primary_ip=self.ip)
        template = self.template(connection=ZabbixHostInterfaceConnectionChoices.DNS)
        self.assertIsNone(desired_interface_values(template, obj))

    def test_pulled_default_port_is_unchanged(self):
        values = desired_interface_values(self.template(), SimpleNamespace(primary_ip=self.ip))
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
        template = self.template(
            type=ZabbixHostInterfaceTypeChoices.SNMP,
            snmp_version=ZabbixHostInterfaceSNMPVersionChoices.V2,
            snmp_bulk=True,
            snmp_community='',
        )
        values = desired_snmp_values(template)
        self.assertEqual(values['community'], '{$SNMP_COMMUNITY}')
        snmp = ZabbixHostInterfaceSNMP(**values)
        snmp.context_name = ''
        self.assertFalse(snmp_differs(snmp, values))
        snmp.bulk = not snmp.bulk
        self.assertTrue(snmp_differs(snmp, values))


class InterfaceRetirementTests(SimpleTestCase):

    def test_adjacent_obsolete_interfaces_are_all_retired(self):
        def interface(template_id, main=False):
            return SimpleNamespace(
                interface_template_id=template_id, type='agent', main=main,
                snapshot=mock.Mock(), delete=mock.Mock(), save=mock.Mock(),
            )

        first = interface(1, main=True)
        second = interface(2)
        retained = interface(3)
        host = SimpleNamespace(
            assigned_object_type_id=1,
            assigned_object_id=1,
            interfaces=SimpleNamespace(all=lambda: [first, second, retained]),
        )
        mixin = ApplyZabbixTemplatesMixin()
        mixin.get_template_matches = mock.Mock(return_value={(1, 1): (object(), [SimpleNamespace(pk=3)])})
        mixin.apply_interface_template = mock.Mock()
        templates = [SimpleNamespace(pk=pk) for pk in (1, 2, 3)]
        with (
            mock.patch('netbox_zabbix.jobs.templates.ZabbixInterfaceTemplate.objects') as template_objects,
            mock.patch('netbox_zabbix.jobs.templates.ZabbixHost.objects') as host_objects,
        ):
            template_objects.filter.return_value = templates
            host_objects.filter.return_value.prefetch_related.return_value = [host]
            mixin.apply_interface_templates([object()])

        first.delete.assert_called_once()
        second.delete.assert_called_once()
        retained.delete.assert_not_called()
        self.assertTrue(retained.main)
