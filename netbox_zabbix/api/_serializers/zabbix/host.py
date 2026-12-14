from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _
from rest_framework import serializers

from dcim.api.serializers_.devicetypes import DeviceTypeSerializer
from dcim.api.serializers_.platforms import PlatformSerializer
from dcim.api.serializers_.roles import DeviceRoleSerializer
from dcim.api.serializers_.sites import (
    LocationSerializer,
    RegionSerializer,
    SiteGroupSerializer,
    SiteSerializer,
)
from extras.api.serializers_.tags import TagSerializer
from ipam.api.serializers_.ip import IPAddressSerializer
from netbox.api.fields import ChoiceField, ContentTypeField
from netbox.api.gfk_fields import GFKSerializerField
from netbox.api.serializers import NetBoxModelSerializer, PrimaryModelSerializer
from tenancy.api.serializers_.tenants import TenantGroupSerializer, TenantSerializer
from virtualization.api.serializers_.clusters import (
    ClusterGroupSerializer,
    ClusterSerializer,
    ClusterTypeSerializer,
)

from netbox_zabbix.api._serializers.zabbix.server import (
    ZabbixProxyGroupSerializer,
    ZabbixProxySerializer,
    ZabbixServerSerializer,
)
from netbox_zabbix.api._serializers.zabbix.template import ZabbixTemplateSerializer
from netbox_zabbix.choices import *
from netbox_zabbix.constants import ZABBIX_ASSIGNMENT_MODELS
from netbox_zabbix.api._serializers.zabbix.automation import ZabbixInterfaceTemplateSerializer
from netbox_zabbix.models.zabbix.automation import ZabbixHostTemplate
from netbox_zabbix.models.zabbix.host import *


__all__ = (
    'ZabbixHostGroupSerializer',
    'ZabbixHostSerializer',
    'ZabbixHostInterfaceSerializer',
    'ZabbixHostInterfaceSNMPSerializer',
    'ZabbixHostTemplateSerializer',
)


class ZabbixHostGroupSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)

    class Meta:
        model = ZabbixHostGroup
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


class ServerRelationshipsValidationMixin:

    def validate(self, data):
        server = data.get('server', getattr(self.instance, 'server', None))
        relationships = {}
        for field in ('templates', 'groups'):
            relationships[field] = data.get(field)
            if relationships[field] is None:
                relationships[field] = list(getattr(self.instance, field).all()) if self.instance else []

        if server is None and any(relationships.values()):
            raise serializers.ValidationError({
                'server': _('A Zabbix server is required to apply templates or host groups.'),
            })
        errors = {}
        if server is not None:
            if any(template.server_id != server.pk for template in relationships['templates']):
                errors['templates'] = _('All templates must belong to the selected Zabbix server.')
            if any(group.server_id != server.pk for group in relationships['groups']):
                errors['groups'] = _('All host groups must belong to the selected Zabbix server.')
        if errors:
            raise serializers.ValidationError(errors)
        return super().validate(data)


class ZabbixHostTemplateSerializer(ServerRelationshipsValidationMixin, PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)
    templates = ZabbixTemplateSerializer(many=True, nested=True, required=False)
    groups = ZabbixHostGroupSerializer(many=True, nested=True, required=False)
    proxy = ZabbixProxySerializer(nested=True, required=False, allow_null=True)
    proxy_group = ZabbixProxyGroupSerializer(nested=True, required=False, allow_null=True)

    regions = RegionSerializer(many=True, nested=True, required=False)
    site_groups = SiteGroupSerializer(many=True, nested=True, required=False)
    sites = SiteSerializer(many=True, nested=True, required=False)
    locations = LocationSerializer(many=True, nested=True, required=False)
    device_types = DeviceTypeSerializer(many=True, nested=True, required=False)
    roles = DeviceRoleSerializer(many=True, nested=True, required=False)
    platforms = PlatformSerializer(many=True, nested=True, required=False)
    cluster_types = ClusterTypeSerializer(many=True, nested=True, required=False)
    cluster_groups = ClusterGroupSerializer(many=True, nested=True, required=False)
    clusters = ClusterSerializer(many=True, nested=True, required=False)
    tenant_groups = TenantGroupSerializer(many=True, nested=True, required=False)
    tenants = TenantSerializer(many=True, nested=True, required=False)
    match_tags = TagSerializer(many=True, nested=True, required=False)

    class Meta:
        model = ZabbixHostTemplate
        fields = (
            'id',
            'url',
            'display',
            'name',
            'managed',
            'server',
            'templates',
            'groups',
            'proxy',
            'proxy_group',
            'regions',
            'site_groups',
            'sites',
            'locations',
            'device_types',
            'roles',
            'platforms',
            'cluster_types',
            'cluster_groups',
            'clusters',
            'tenant_groups',
            'tenants',
            'match_tags',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')

    def validate(self, data):
        server = data.get('server', getattr(self.instance, 'server', None))
        errors = {}
        for field in ('groups', 'templates'):
            objects = data.get(field)
            if objects is None:
                objects = getattr(self.instance, field).all() if self.instance else []
            if any(obj.server_id != getattr(server, 'pk', None) for obj in objects):
                errors[field] = 'All selected objects must belong to the selected Zabbix server.'
        if errors:
            raise serializers.ValidationError(errors)
        return super().validate(data)


class ZabbixHostSerializer(ServerRelationshipsValidationMixin, PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True)
    status = ChoiceField(choices=ZabbixHostStatusChoices, required=False)
    groups = ZabbixHostGroupSerializer(many=True, nested=True)
    templates = ZabbixTemplateSerializer(many=True, nested=True, required=False)
    proxy = ZabbixProxySerializer(nested=True, required=False, allow_null=True)
    proxy_group = ZabbixProxyGroupSerializer(nested=True, required=False, allow_null=True)
    assigned_object_type = ContentTypeField(
        queryset=ContentType.objects.filter(ZABBIX_ASSIGNMENT_MODELS),
        required=False,
        allow_null=True,
    )
    assigned_object = GFKSerializerField(read_only=True)
    host_template = ZabbixHostTemplateSerializer(nested=True, read_only=True)
    has_pending_changes = serializers.BooleanField(read_only=True)

    class Meta:
        model = ZabbixHost
        fields = (
            'id',
            'url',
            'display',
            'server',
            'zid',
            'status',
            'groups',
            'templates',
            'proxy',
            'proxy_group',
            'assigned_object_type',
            'assigned_object_id',
            'assigned_object',
            'host_template',
            'last_synced',
            'discovered',
            'has_pending_changes',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'zid')
        read_only_fields = ('zid', 'last_synced', 'discovered')

    def validate(self, data):
        server = data.get('server', getattr(self.instance, 'server', None))
        errors = {}
        for field in ('groups', 'templates'):
            objects = data.get(field)
            if objects is None:
                objects = getattr(self.instance, field).all() if self.instance else []
            if any(obj.server_id != getattr(server, 'pk', None) for obj in objects):
                errors[field] = 'All selected objects must belong to the selected Zabbix server.'
        if errors:
            raise serializers.ValidationError(errors)
        return super().validate(data)


class ZabbixHostInterfaceSerializer(PrimaryModelSerializer):
    host = ZabbixHostSerializer(nested=True)
    type = ChoiceField(choices=ZabbixHostInterfaceTypeChoices)
    connection = ChoiceField(choices=ZabbixHostInterfaceConnectionChoices)
    ip = IPAddressSerializer(nested=True, required=False, allow_null=True)
    interface_template = ZabbixInterfaceTemplateSerializer(nested=True, read_only=True)

    class Meta:
        model = ZabbixHostInterface
        fields = (
            'id',
            'url',
            'display',
            'host',
            'zid',
            'type',
            'main',
            'connection',
            'ip',
            'dns',
            'port',
            'interface_template',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'zid', 'type')
        read_only_fields = ('zid',)


class ZabbixHostInterfaceSNMPSerializer(NetBoxModelSerializer):
    interface = ZabbixHostInterfaceSerializer(nested=True)
    version = ChoiceField(choices=ZabbixHostInterfaceSNMPVersionChoices)
    security_level = ChoiceField(
        choices=ZabbixHostInterfaceSNMPSecurityChoices, required=False, allow_blank=True
    )
    auth_protocol = ChoiceField(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices, required=False, allow_blank=True
    )
    priv_protocol = ChoiceField(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices, required=False, allow_blank=True
    )

    class Meta:
        model = ZabbixHostInterfaceSNMP
        fields = (
            'id',
            'url',
            'display',
            'interface',
            'version',
            'bulk',
            'max_repetitions',
            'community',
            'context_name',
            'security_name',
            'security_level',
            'auth_protocol',
            'auth_passphrase',
            'priv_protocol',
            'priv_passphrase',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'version')
        extra_kwargs = {
            'auth_passphrase': {'write_only': True},
            'priv_passphrase': {'write_only': True},
        }
