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
    def test_pending_changes_of_discovered_hosts_are_limited_to_macros(self):
        plain, discovered = ZabbixHost.pending_changes_q().children
        self.assertIn(('discovered', False), plain.children)
        self.assertEqual(
            discovered.children, [('discovered', True), ('zid__isnull', False), ('macros__last_updated__gt', mock.ANY)]
        )

    def test_push_host_only_pushes_macros_of_discovered(self):
        api = mock.Mock()
        mixin = PushZabbixHostsMixin()
        mixin.logger = mock.Mock()
        host = ZabbixHost(pk=1, zid=10084, discovered=True)
        with (
            mock.patch.object(mixin, 'push_macros') as push_macros,
            mock.patch('netbox_zabbix.jobs.sync_push.ZabbixHost.objects') as objects,
        ):
            mixin.push_host(api, host)
        push_macros.assert_called_once_with(api, host)
        objects.filter.assert_called_once_with(pk=1)
        self.assertEqual(api.mock_calls, [])

    def test_update_rejected_as_discovered_switches_to_macro_push(self):
        api = mock.Mock()
        api.host.update.side_effect = Exception('Cannot update "host" for a discovered host')
        mixin = PushZabbixHostsMixin()
        mixin.logger = mock.Mock()
        host = mock.Mock(pk=1, zid=10084, discovered=False)
        host.assigned_object.name = 'host1'
        host.interfaces.select_related.return_value = []
        with (
            mock.patch.object(mixin, 'build_host', return_value={}),
            mock.patch.object(mixin, 'push_interfaces') as push_interfaces,
            mock.patch.object(mixin, 'push_discovered_host') as push_discovered,
            mock.patch('netbox_zabbix.jobs.sync_push.ZabbixHost.objects') as objects,
        ):
            mixin.push_host(api, host)
        self.assertTrue(host.discovered)
        objects.filter.return_value.update.assert_called_with(discovered=True)
        push_interfaces.assert_not_called()
        push_discovered.assert_called_once_with(api, host)

    def test_other_update_errors_are_raised(self):
        api = mock.Mock()
        api.host.update.side_effect = RuntimeError('Something else')
        mixin = PushZabbixHostsMixin()
        mixin.logger = mock.Mock()
        host = mock.Mock(pk=1, zid=10084, discovered=False)
        host.assigned_object.name = 'host1'
        host.interfaces.select_related.return_value = []
        with (
            mock.patch.object(mixin, 'build_host', return_value={}),
            mock.patch.object(mixin, 'push_discovered_host') as push_discovered,
            self.assertRaises(RuntimeError),
        ):
            mixin.push_host(api, host)
        push_discovered.assert_not_called()

    def test_deletion_not_propagated(self):
        with mock.patch('netbox_zabbix.signals.sync.transaction.on_commit') as on_commit:
            handle_host_deleted(ZabbixHost, ZabbixHost(pk=1, server_id=1, zid=10084, discovered=True))
            on_commit.assert_not_called()
            handle_host_deleted(ZabbixHost, ZabbixHost(pk=1, server_id=1, zid=10084, discovered=False))
            on_commit.assert_called_once()
