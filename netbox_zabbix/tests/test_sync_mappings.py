"""
Database-free tests for the NetBox <-> Zabbix field mappings.
"""
from django.test import SimpleTestCase
from netaddr import IPNetwork

from ipam.models import IPAddress

from netbox_zabbix.choices import *
from netbox_zabbix.jobs.common import is_pulling, pulling
from netbox_zabbix.jobs.sync_push import DEFAULT_SNMP_DETAILS, PushZabbixHostsMixin
from netbox_zabbix.jobs.zabbix import DESCRIPTION_MAX_LENGTH, SyncZabbixSyncMixin, _zid
from netbox_zabbix.models import ZabbixHostInterface, ZabbixHostInterfaceSNMP


class ChoiceMappingTests(SimpleTestCase):

    def test_round_trip(self):
        for choiceset in (
            ZabbixHostStatusChoices,
            ZabbixHostInterfaceTypeChoices,
            ZabbixHostInterfaceSNMPVersionChoices,
            ZabbixHostInterfaceSNMPSecurityChoices,
            ZabbixHostInterfaceSNMPAuthProtocolChoices,
            ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
        ):
            values = {value for value, *_ in choiceset.CHOICES}
            self.assertEqual(set(choiceset.MAPPING.values()), values, choiceset.__name__)
            for zabbix_value, netbox_value in choiceset.MAPPING.items():
                self.assertEqual(choiceset.from_zabbix(zabbix_value), netbox_value)
                self.assertEqual(choiceset.to_zabbix(netbox_value), zabbix_value)

    def test_from_zabbix_accepts_integers_and_unknowns(self):
        self.assertEqual(ZabbixHostInterfaceTypeChoices.from_zabbix(2), ZabbixHostInterfaceTypeChoices.SNMP)
        self.assertIsNone(ZabbixHostInterfaceTypeChoices.from_zabbix('99'))
        self.assertIsNone(ZabbixHostInterfaceTypeChoices.from_zabbix(None))


class HelperTests(SimpleTestCase):

    def test_zid(self):
        self.assertEqual(_zid('10084'), 10084)
        self.assertIsNone(_zid('0'))
        self.assertIsNone(_zid(''))
        self.assertIsNone(_zid(None))

    def test_pulling_context(self):
        self.assertFalse(is_pulling())
        with pulling():
            self.assertTrue(is_pulling())
        self.assertFalse(is_pulling())

    def test_long_description_is_kept_in_comments(self):
        interface = ZabbixHostInterface()
        description = 'x' * (DESCRIPTION_MAX_LENGTH + 10)
        SyncZabbixSyncMixin.set_description(interface, {'description': description})
        self.assertEqual(len(interface.description), DESCRIPTION_MAX_LENGTH)
        self.assertEqual(interface.comments, description)


class InterfacePayloadTests(SimpleTestCase):

    def test_agent_interface(self):
        interface = ZabbixHostInterface(
            type=ZabbixHostInterfaceTypeChoices.AGENT,
            connection=ZabbixHostInterfaceConnectionChoices.IP,
            main=True,
            ip=IPAddress(address=IPNetwork('192.0.2.10/24')),
        )
        self.assertEqual(
            PushZabbixHostsMixin.build_interface(interface),
            {'type': '1', 'main': '1', 'useip': '1', 'ip': '192.0.2.10', 'dns': '', 'port': '10050'},
        )

    def test_snmp_interface_without_settings_uses_defaults(self):
        interface = ZabbixHostInterface(
            type=ZabbixHostInterfaceTypeChoices.SNMP,
            connection=ZabbixHostInterfaceConnectionChoices.DNS,
            dns='router.example.com',
            port='1161',
        )
        data = PushZabbixHostsMixin.build_interface(interface)
        self.assertEqual(data['useip'], '0')
        self.assertEqual(data['port'], '1161')
        self.assertEqual(data['details'], DEFAULT_SNMP_DETAILS)

    def test_snmpv3_auth_priv(self):
        interface = ZabbixHostInterface(type=ZabbixHostInterfaceTypeChoices.SNMP)
        interface.snmp = ZabbixHostInterfaceSNMP(
            version=ZabbixHostInterfaceSNMPVersionChoices.V3,
            bulk=False,
            max_repetitions=20,
            security_name='netbox',
            security_level=ZabbixHostInterfaceSNMPSecurityChoices.AP,
            auth_protocol=ZabbixHostInterfaceSNMPAuthProtocolChoices.SHA256,
            auth_passphrase='auth-secret',
            priv_protocol=ZabbixHostInterfaceSNMPPrivacyProtocolChoices.AES256,
            priv_passphrase='priv-secret',
        )
        self.assertEqual(
            PushZabbixHostsMixin.build_snmp_details(interface),
            {
                'version': '3',
                'bulk': '0',
                'max_repetitions': '20',
                'securityname': 'netbox',
                'contextname': '',
                'securitylevel': '2',
                'authprotocol': '3',
                'authpassphrase': 'auth-secret',
                'privprotocol': '3',
                'privpassphrase': 'priv-secret',
            },
        )


class SNMPPullTests(SimpleTestCase):

    def test_v2(self):
        snmp = ZabbixHostInterfaceSNMP(security_name='stale')
        SyncZabbixSyncMixin.apply_snmp_details(
            snmp, {'version': '2', 'bulk': '0', 'community': 'public', 'max_repetitions': '15'}
        )
        self.assertEqual(snmp.version, ZabbixHostInterfaceSNMPVersionChoices.V2)
        self.assertFalse(snmp.bulk)
        self.assertEqual(snmp.max_repetitions, 15)
        self.assertEqual(snmp.community, 'public')
        self.assertIsNone(snmp.security_name)

    def test_v3_keeps_existing_passphrases_when_not_returned(self):
        snmp = ZabbixHostInterfaceSNMP(auth_passphrase='old-auth', priv_passphrase='old-priv')
        SyncZabbixSyncMixin.apply_snmp_details(snmp, {
            'version': '3',
            'securityname': 'netbox',
            'securitylevel': '2',
            'authprotocol': '1',
            'privprotocol': '1',
        })
        self.assertEqual(snmp.security_level, ZabbixHostInterfaceSNMPSecurityChoices.AP)
        self.assertEqual(snmp.auth_protocol, ZabbixHostInterfaceSNMPAuthProtocolChoices.SHA1)
        self.assertEqual(snmp.priv_protocol, ZabbixHostInterfaceSNMPPrivacyProtocolChoices.AES128)
        self.assertEqual(snmp.auth_passphrase, 'old-auth')
        self.assertEqual(snmp.priv_passphrase, 'old-priv')
        self.assertIsNone(snmp.community)

    def test_round_trip(self):
        source = ZabbixHostInterface(type=ZabbixHostInterfaceTypeChoices.SNMP)
        source.snmp = ZabbixHostInterfaceSNMP(
            version=ZabbixHostInterfaceSNMPVersionChoices.V3,
            bulk=True,
            max_repetitions=10,
            security_name='netbox',
            context_name='ctx',
            security_level=ZabbixHostInterfaceSNMPSecurityChoices.ANP,
            auth_protocol=ZabbixHostInterfaceSNMPAuthProtocolChoices.MD5,
            auth_passphrase='secret',
        )
        target = ZabbixHostInterfaceSNMP()
        SyncZabbixSyncMixin.apply_snmp_details(target, PushZabbixHostsMixin.build_snmp_details(source))
        for field in (
            'version', 'bulk', 'max_repetitions', 'security_name', 'context_name',
            'security_level', 'auth_protocol', 'auth_passphrase', 'priv_protocol',
        ):
            self.assertEqual(getattr(target, field), getattr(source.snmp, field), field)
