"""
Database-free tests for the per-host sync and pending changes actions (REST API and UI).
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from netbox_zabbix.api.views import (
    ZabbixHostInterfaceSNMPViewSet,
    ZabbixHostInterfaceViewSet,
    ZabbixHostMacroViewSet,
    ZabbixHostViewSet,
)


class HostActionRoutingTests(SimpleTestCase):

    def test_api_actions(self):
        for viewset in (
            ZabbixHostViewSet, ZabbixHostInterfaceViewSet, ZabbixHostInterfaceSNMPViewSet, ZabbixHostMacroViewSet
        ):
            actions = {a.url_path: a for a in viewset.get_extra_actions()}
            self.assertTrue(actions['sync'].detail)
            self.assertEqual(set(actions['sync'].mapping), {'post'})
            self.assertTrue(actions['pending-changes'].detail)
            self.assertEqual(set(actions['pending-changes'].mapping), {'get'})

    def test_ui_urls(self):
        for model in ('zabbixhost', 'zabbixhostinterface', 'zabbixhostmacro'):
            for name in ('host_sync', 'pending_changes'):
                reverse(f'plugins:netbox_zabbix:{model}_{name}', kwargs={'pk': 1})


@mock.patch('netbox_zabbix.api.views.mixins.JobSerializer')
@mock.patch('netbox_zabbix.jobs.ManualSyncZabbixHost.enqueue_once')
@mock.patch('netbox_zabbix.api.views.mixins.ZabbixHost.objects')
@mock.patch('netbox_zabbix.api.views.mixins.get_object_or_404')
class HostSyncActionTests(SimpleTestCase):

    def call(self, get_object, objects, sync_error):
        host = mock.Mock(**{'get_sync_error.return_value': sync_error})
        get_object.return_value = SimpleNamespace(zabbix_host=host)
        objects.restrict.return_value.filter.return_value.exists.return_value = True
        viewset = ZabbixHostInterfaceViewSet()
        viewset.queryset = mock.MagicMock()
        return host, viewset.sync(SimpleNamespace(user=mock.sentinel.user), pk=1)

    def test_enqueues_job_for_single_host(self, get_object, objects, enqueue_once, serializer):
        serializer.return_value.data = {'id': 5}
        host, response = self.call(get_object, objects, None)
        enqueue_once.assert_called_once_with(instance=host, user=mock.sentinel.user)
        self.assertEqual(response.data, {'id': 5})

    def test_rejects_hosts_which_cannot_be_synced(self, get_object, objects, enqueue_once, serializer):
        _, response = self.call(get_object, objects, 'No pending changes')
        self.assertEqual(response.status_code, 400)
        enqueue_once.assert_not_called()
