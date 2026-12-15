from django.contrib.contenttypes.models import ContentType

from netbox.api.fields import ChoiceField, ContentTypeField
from netbox.api.serializers import PrimaryModelSerializer

from netbox_zabbix.api._serializers.zabbix.server import (
    ZabbixProxyGroupSerializer,
    ZabbixProxySerializer,
    ZabbixServerSerializer,
)
from netbox_zabbix.choices import *
from netbox_zabbix.models.zabbix.automation import HOST_RULE_OBJECT_TYPES, ZabbixHostRule, ZabbixInterfaceRule

__all__ = (
    'ZabbixHostRuleSerializer',
    'ZabbixInterfaceRuleSerializer',
)


class ZabbixHostRuleSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)
    object_type = ContentTypeField(
        queryset=ContentType.objects.filter(HOST_RULE_OBJECT_TYPES),
    )
    proxy = ZabbixProxySerializer(nested=True, required=False, allow_null=True)
    proxy_group = ZabbixProxyGroupSerializer(nested=True, required=False, allow_null=True)

    class Meta:
        model = ZabbixHostRule
        fields = (
            'id',
            'url',
            'display',
            'name',
            'enabled',
            'weight',
            'server',
            'object_type',
            'conditions',
            'proxy',
            'proxy_group',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')


class ZabbixInterfaceRuleSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True, required=False, allow_null=True)
    object_type = ContentTypeField(
        queryset=ContentType.objects.filter(HOST_RULE_OBJECT_TYPES),
    )
    type = ChoiceField(choices=ZabbixHostInterfaceTypeChoices)
    connection = ChoiceField(choices=ZabbixHostInterfaceConnectionChoices, required=False)
    snmp_version = ChoiceField(choices=ZabbixHostInterfaceSNMPVersionChoices, required=False, allow_blank=True)
    snmp_security_level = ChoiceField(
        choices=ZabbixHostInterfaceSNMPSecurityChoices, required=False, allow_blank=True
    )
    snmp_auth_protocol = ChoiceField(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices, required=False, allow_blank=True
    )
    snmp_priv_protocol = ChoiceField(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices, required=False, allow_blank=True
    )

    class Meta:
        model = ZabbixInterfaceRule
        fields = (
            'id',
            'url',
            'display',
            'name',
            'enabled',
            'server',
            'object_type',
            'conditions',
            'type',
            'connection',
            'port',
            'snmp_version',
            'snmp_bulk',
            'snmp_max_repetitions',
            'snmp_community',
            'snmp_context_name',
            'snmp_security_name',
            'snmp_security_level',
            'snmp_auth_protocol',
            'snmp_auth_passphrase',
            'snmp_priv_protocol',
            'snmp_priv_passphrase',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'type')
        extra_kwargs = {
            'snmp_auth_passphrase': {'write_only': True},
            'snmp_priv_passphrase': {'write_only': True},
        }
