"""
Database-free tests for host relationship validation.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from netbox.api.serializers import PrimaryModelSerializer
from rest_framework import serializers

from netbox_zabbix.api._serializers.zabbix.host import ZabbixHostSerializer


class ServerRelationshipValidationTests(SimpleTestCase):

    def setUp(self):
        self.server = SimpleNamespace(pk=1)
        self.other_server = SimpleNamespace(pk=2)
        self.local = SimpleNamespace(server_id=1)
        self.foreign = SimpleNamespace(server_id=2)
        patcher = mock.patch.object(PrimaryModelSerializer, 'validate', side_effect=lambda data: data)
        patcher.start()
        self.addCleanup(patcher.stop)

    def instance(self, server=None, groups=(), templates=()):
        return SimpleNamespace(
            server=server,
            groups=SimpleNamespace(all=lambda: groups),
            templates=SimpleNamespace(all=lambda: templates),
        )

    def test_create_and_update_relationships(self):
        for serializer_class in (ZabbixHostSerializer,):
            for field in ('groups', 'templates'):
                with self.subTest(serializer=serializer_class.__name__, field=field):
                    serializer = serializer_class()
                    data = {'server': self.server, field: [self.local]}
                    self.assertEqual(serializer.validate(data), data)
                    with self.assertRaises(serializers.ValidationError) as error:
                        serializer.validate({'server': self.server, field: [self.foreign]})
                    self.assertIn(field, error.exception.detail)

                    serializer = serializer_class(instance=self.instance(server=self.server))
                    with self.assertRaises(serializers.ValidationError) as error:
                        serializer.validate({field: [self.foreign]})
                    self.assertIn(field, error.exception.detail)

    def test_server_change_checks_retained_relationships(self):
        for serializer_class in (ZabbixHostSerializer,):
            with self.subTest(serializer=serializer_class.__name__):
                serializer = serializer_class(instance=self.instance(
                    server=self.server, groups=[self.local], templates=[self.local],
                ))
                with self.assertRaises(serializers.ValidationError) as error:
                    serializer.validate({'server': self.other_server})
                self.assertEqual(set(error.exception.detail), {'groups', 'templates'})
                data = {'server': self.other_server, 'groups': [], 'templates': [self.foreign]}
                self.assertEqual(serializer.validate(data), data)
                self.assertEqual(serializer.validate({}), {})

    def test_relationships_require_a_server(self):
        for serializer_class in (ZabbixHostSerializer,):
            with self.subTest(serializer=serializer_class.__name__):
                serializer = serializer_class(instance=self.instance(groups=[self.local]))
                with self.assertRaises(serializers.ValidationError) as error:
                    serializer.validate({})
                self.assertIn('server', error.exception.detail)

    def test_host_groups_are_optional(self):
        self.assertFalse(ZabbixHostSerializer().fields['groups'].required)
        data = {'server': self.server}
        self.assertEqual(ZabbixHostSerializer().validate(data), data)
