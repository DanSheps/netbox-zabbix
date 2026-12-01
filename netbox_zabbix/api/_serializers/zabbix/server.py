from rest_framework import serializers

from netbox.api.serializers import PrimaryModelSerializer

from netbox_zabbix.models.zabbix.server import *


__all__ = (
    'ZabbixServerSerializer',
    'ZabbixProxyGroupSerializer',
    'ZabbixProxySerializer',
)


class ZabbixServerSerializer(PrimaryModelSerializer):
    api_token = serializers.CharField(max_length=255, write_only=True)

    class Meta:
        model = ZabbixServer
        fields = (
            'id',
            'url',
            'display',
            'name',
            'api_url',
            'api_token',
            'enabled',
            'validate_certificates',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')


class ZabbixProxyGroupSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)

    class Meta:
        model = ZabbixProxyGroup
        fields = (
            'id',
            'url',
            'display',
            'server',
            'zid',
            'name',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')


class ZabbixProxySerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)
    group = ZabbixProxyGroupSerializer(nested=True, required=False, allow_null=True)

    class Meta:
        model = ZabbixProxy
        fields = (
            'id',
            'url',
            'display',
            'server',
            'zid',
            'name',
            'group',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')
