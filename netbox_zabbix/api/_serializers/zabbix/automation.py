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
from netbox.api.fields import ChoiceField
from netbox.api.serializers import PrimaryModelSerializer
from tenancy.api.serializers_.tenants import TenantGroupSerializer, TenantSerializer
from virtualization.api.serializers_.clusters import (
    ClusterGroupSerializer,
    ClusterSerializer,
    ClusterTypeSerializer,
)

from netbox_zabbix.choices import *
from netbox_zabbix.models.zabbix.automation import ZabbixInterfaceTemplate

__all__ = (
    'ZabbixInterfaceTemplateSerializer',
)


class ZabbixInterfaceTemplateSerializer(PrimaryModelSerializer):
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
        model = ZabbixInterfaceTemplate
        fields = (
            'id',
            'url',
            'display',
            'name',
            'enabled',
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
        brief_fields = ('id', 'url', 'display', 'name', 'type')
        extra_kwargs = {
            'snmp_auth_passphrase': {'write_only': True},
            'snmp_priv_passphrase': {'write_only': True},
        }
