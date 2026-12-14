"""
Database-free tests for the handling of discovered hosts (hosts created in Zabbix from a host prototype).
"""
from unittest import mock

from django.test import SimpleTestCase

from netbox_zabbix.constants import ZABBIX_HOST_FLAG_DISCOVERED
from netbox_zabbix.jobs.sync_push import PushZabbixHostsMixin
from netbox_zabbix.jobs.zabbix import SyncZabbixSyncMixin
from netbox_zabbix.models import ZabbixHost
from netbox_zabbix.signals.sync import handle_host_deleted


class DiscoveredPullTests(SimpleTestCase):

    def apply(self, item, **entry):
        SyncZabbixSyncMixin().apply_zabbixhost(item, {'host': 'host1', 'status': '0', **entry}, server=None)
        return item

    def test_discovered_flag(self):
        item = self.apply(ZabbixHost(assigned_object_id=1), flags=ZABBIX_HOST_FLAG_DISCOVERED)
        self.assertTrue(item.discovered)

    def test_plain_flag(self):
        item = self.apply(ZabbixHost(assigned_object_id=1, discovered=True), flags='0')
        self.assertFalse(item.discovered)

    def test_missing_flag_leaves_value_unchanged(self):
        item = self.apply(ZabbixHost(assigned_object_id=1, discovered=True))
        self.assertTrue(item.discovered)


class DiscoveredPushTests(SimpleTestCase):

    def test_pending_changes_excludes_discovered(self):
        self.assertIn(('discovered', False), ZabbixHost.pending_changes_q().children)

    def test_push_host_skips_discovered(self):
        api = mock.Mock()
        PushZabbixHostsMixin().push_host(api, ZabbixHost(pk=1, zid=10084, discovered=True))
        self.assertEqual(api.mock_calls, [])

    def test_deletion_not_propagated(self):
        with mock.patch('netbox_zabbix.signals.sync.transaction.on_commit') as on_commit:
            handle_host_deleted(ZabbixHost, ZabbixHost(pk=1, server_id=1, zid=10084, discovered=True))
            on_commit.assert_not_called()
            handle_host_deleted(ZabbixHost, ZabbixHost(pk=1, server_id=1, zid=10084, discovered=False))
            on_commit.assert_called_once()
