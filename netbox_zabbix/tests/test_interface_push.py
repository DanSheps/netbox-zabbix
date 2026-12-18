"""
Database-free tests for pushing host interfaces. Zabbix 8.0 removed the hostinterface write methods, so interfaces are
managed through host.update.
"""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from netbox_zabbix.jobs.sync_push import PushZabbixHostsMixin, delete_zabbix_object

AGENT = {'type': '1', 'useip': '1', 'ip': '192.0.2.1', 'dns': '', 'port': '10050'}


def remote_interface(interfaceid, main='1', **kwargs):
    return {'interfaceid': str(interfaceid), 'hostid': '10084', **AGENT, 'main': main, **kwargs}


class PushInterfacesTests(SimpleTestCase):
    def push(self, api, interfaces, payloads):
        host = SimpleNamespace(zid=10084)
        mixin = PushZabbixHostsMixin()
        by_pk = {interface.pk: payload for interface, payload in zip(interfaces, payloads)}
        with (
            mock.patch.object(PushZabbixHostsMixin, 'build_interface', side_effect=lambda i: dict(by_pk[i.pk])),
            mock.patch('netbox_zabbix.jobs.sync_push.ZabbixHostInterface.objects') as objects,
        ):
            mixin.push_interfaces(api, host, interfaces)
        return objects

    def test_uses_host_update(self):
        api = mock.Mock()
        api.hostinterface.get.side_effect = [
            [remote_interface(1)],
            [remote_interface(1), remote_interface(2, main='0', ip='192.0.2.2')],
        ]
        existing = SimpleNamespace(pk=1, zid=1)
        new = SimpleNamespace(pk=2, zid=None)
        objects = self.push(api, [existing, new], [{**AGENT, 'main': '1'}, {**AGENT, 'main': '0', 'ip': '192.0.2.2'}])

        api.hostinterface.update.assert_not_called()
        api.hostinterface.create.assert_not_called()
        api.host.update.assert_called_once_with(
            hostid='10084',
            interfaces=[{**AGENT, 'main': '1', 'interfaceid': '1'}, {**AGENT, 'main': '0', 'ip': '192.0.2.2'}],
        )
        self.assertEqual(new.zid, 2)
        objects.filter.assert_called_once_with(pk=2)
        objects.filter.return_value.update.assert_called_once_with(zid=2)

    def test_preserves_untracked_interfaces(self):
        api = mock.Mock()
        api.hostinterface.get.return_value = [remote_interface(1, main='0'), remote_interface(5, main='1')]
        self.push(api, [SimpleNamespace(pk=1, zid=1)], [{**AGENT, 'main': '1'}])

        api.host.update.assert_called_once_with(
            hostid='10084',
            interfaces=[{**AGENT, 'main': '1', 'interfaceid': '1'}, {'interfaceid': '5', 'main': '0'}],
        )

    def test_stale_zid_is_recreated(self):
        api = mock.Mock()
        api.hostinterface.get.side_effect = [[], [remote_interface(7)]]
        interface = SimpleNamespace(pk=1, zid=3)
        self.push(api, [interface], [{**AGENT, 'main': '1'}])

        api.host.update.assert_called_once_with(hostid='10084', interfaces=[{**AGENT, 'main': '1'}])
        self.assertEqual(interface.zid, 7)

    def test_duplicate_default_interface_is_ignored(self):
        api = mock.Mock()
        api.hostinterface.get.return_value = [remote_interface(1)]
        api.host.update.side_effect = Exception('Host cannot have more then one default interface of the same type')
        new = SimpleNamespace(pk=2, zid=None)
        objects = self.push(api, [new], [{**AGENT, 'main': '1', 'ip': '192.0.2.2'}])

        self.assertIsNone(new.zid)
        objects.filter.assert_not_called()

    def test_other_interface_errors_are_raised(self):
        api = mock.Mock()
        api.hostinterface.get.return_value = []
        api.host.update.side_effect = RuntimeError('Something else')
        with self.assertRaises(RuntimeError):
            self.push(api, [SimpleNamespace(pk=1, zid=None)], [{**AGENT, 'main': '1'}])

    def test_no_interfaces(self):
        api = mock.Mock()
        api.hostinterface.get.return_value = []
        self.push(api, [], [])
        api.host.update.assert_not_called()


class DeleteInterfaceTests(SimpleTestCase):
    def test_delete_uses_host_update(self):
        api = mock.Mock()
        api.hostinterface.get.side_effect = [[remote_interface(2)], [{'interfaceid': '1'}, {'interfaceid': '2'}]]
        with mock.patch('netbox_zabbix.jobs.sync_push.get_zabbix_api', return_value=api):
            delete_zabbix_object('server', 'hostinterface', 2)

        api.hostinterface.delete.assert_not_called()
        api.host.update.assert_called_once_with(hostid='10084', interfaces=[{'interfaceid': '1'}])

    def test_delete_missing_interface(self):
        api = mock.Mock()
        api.hostinterface.get.return_value = []
        with mock.patch('netbox_zabbix.jobs.sync_push.get_zabbix_api', return_value=api):
            delete_zabbix_object('server', 'hostinterface', 2)
        api.host.update.assert_not_called()

    def test_delete_macro_unchanged(self):
        api = mock.Mock()
        api.usermacro.get.return_value = [{'hostmacroid': '9'}]
        with mock.patch('netbox_zabbix.jobs.sync_push.get_zabbix_api', return_value=api):
            delete_zabbix_object('server', 'usermacro', 9)
        api.usermacro.delete.assert_called_once_with('9')
