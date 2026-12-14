"""
Database-free tests for the host sync and pending changes API actions.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied

from netbox_zabbix.api.views import (
    ZabbixHostInterfaceSNMPViewSet,
    ZabbixHostInterfaceViewSet,
    ZabbixHostMacroViewSet,
    ZabbixHostViewSet,
)
from netbox_zabbix.api.views.mixins import ZabbixHostActionPermission


def make_host(**kwargs):
    attrs = {'pk': 1, 'discovered': False, 'server': SimpleNamespace(enabled=True), 'has_pending_changes': True}
    attrs.update(kwargs)
    return SimpleNamespace(**attrs)


class HostActionRoutingTests(SimpleTestCase):

    def test_actions_are_detail_posts(self):
        for viewset in (
            ZabbixHostViewSet, ZabbixHostInterfaceViewSet, ZabbixHostInterfaceSNMPViewSet, ZabbixHostMacroViewSet
        ):
            actions = {a.url_path: a for a in viewset.get_extra_actions()}
            for url_path in ('sync', 'pending-changes'):
                self.assertIn(url_path, actions)
                self.assertTrue(actions[url_path].detail)
                self.assertEqual(set(actions[url_path].mapping), {'post'})

    def test_host_resolution(self):
        host = make_host()
        interface = SimpleNamespace(host=host)
        self.assertIs(ZabbixHostViewSet().get_zabbix_host(host), host)
        self.assertIs(ZabbixHostInterfaceViewSet().get_zabbix_host(interface), host)
        self.assertIs(ZabbixHostInterfaceSNMPViewSet().get_zabbix_host(SimpleNamespace(interface=interface)), host)
        self.assertIs(ZabbixHostMacroViewSet().get_zabbix_host(SimpleNamespace(host=host)), host)

    def test_action_permission_requires_view(self):
        self.assertEqual(ZabbixHostActionPermission.perms_map['POST'], ['%(app_label)s.view_%(model_name)s'])
        viewset = ZabbixHostViewSet()
        viewset.action = 'sync'
        self.assertIsInstance(viewset.get_permissions()[0], ZabbixHostActionPermission)


@mock.patch('netbox_zabbix.api.views.mixins.JobSerializer')
@mock.patch('netbox_zabbix.jobs.ManualSyncZabbixHost.enqueue_once')
@mock.patch('netbox_zabbix.api.views.mixins.ZabbixHost.objects')
class HostSyncActionTests(SimpleTestCase):

    def call(self, host):
        viewset = ZabbixHostInterfaceViewSet()
        request = SimpleNamespace(user=mock.sentinel.user)
        with mock.patch.object(viewset, 'get_action_host', return_value=host):
            return viewset.sync(request, pk=1)

    def test_enqueues_job_for_single_host(self, objects, enqueue_once, serializer):
        objects.restrict.return_value.filter.return_value.exists.return_value = True
        serializer.return_value.data = {'id': 5}
        host = make_host()
        response = self.call(host)
        enqueue_once.assert_called_once_with(instance=host, user=mock.sentinel.user)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'id': 5})

    def test_requires_change_permission(self, objects, enqueue_once, serializer):
        objects.restrict.return_value.filter.return_value.exists.return_value = False
        with self.assertRaises(PermissionDenied):
            self.call(make_host())
        objects.restrict.assert_called_once_with(mock.sentinel.user, 'change')
        enqueue_once.assert_not_called()

    def test_rejects_hosts_which_cannot_be_synced(self, objects, enqueue_once, serializer):
        objects.restrict.return_value.filter.return_value.exists.return_value = True
        for host in (
            make_host(has_pending_changes=False),
            make_host(discovered=True),
            make_host(server=SimpleNamespace(enabled=False)),
        ):
            self.assertEqual(self.call(host).status_code, 400)
        enqueue_once.assert_not_called()
