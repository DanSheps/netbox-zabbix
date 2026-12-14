import django_filters
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q

from django.utils.translation import gettext as _

from ipam.models import IPAddress
from netbox.filtersets import PrimaryModelFilterSet, NetBoxModelFilterSet
from netbox_zabbix.constants import ZABBIX_ASSIGNMENT_MODELS
from netbox_zabbix.choices import (
    ZabbixHostInterfaceConnectionChoices,
    ZabbixHostInterfaceSNMPAuthProtocolChoices,
    ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    ZabbixHostInterfaceSNMPSecurityChoices,
    ZabbixHostInterfaceSNMPVersionChoices,
    ZabbixHostInterfaceTypeChoices,
    ZabbixHostMacroTypeChoices,
    ZabbixHostStatusChoices,
)
from utilities.filters import ContentTypeFilter
from utilities.filtersets import register_filterset

from netbox_zabbix.models import *
from netbox_zabbix.models.zabbix.automation import MATCH_CRITERIA

__all__ = (
    'ZabbixHostGroupFilterSet',
    'ZabbixHostFilterSet',
    'ZabbixHostInterfaceFilterSet',
    'ZabbixHostInterfaceSNMPFilterSet',
    'ZabbixHostMacroFilterSet',
    'ZabbixHostTemplateFilterSet',
    'ZabbixInterfaceTemplateFilterSet',
)


@register_filterset
class ZabbixHostGroupFilterSet(PrimaryModelFilterSet):
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    server = django_filters.ModelMultipleChoiceFilter(
        field_name="server__name",
        queryset=ZabbixServer.objects.all(),
        to_field_name="name",
        label=_("Server (Name)"),
    )
    host_template_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host_templates',
        queryset=ZabbixHostTemplate.objects.all(),
        label=_('Template (ID)'),
    )
    host_template = django_filters.ModelMultipleChoiceFilter(
        field_name="host_templates__name",
        queryset=ZabbixHostTemplate.objects.all(),
        to_field_name="name",
        label=_("Template (Name)"),
    )
    rule_id = django_filters.ModelMultipleChoiceFilter(
        field_name='rules',
        queryset=ZabbixRule.objects.all(),
        label=_('Rule (ID)'),
    )

    class Meta:
        model = ZabbixHostGroup
        fields = [
            'id',
            'q',
            'zid',
            'name',
            'description',
            'server_id',
            'server',
        ]

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset

        qs_filter = Q(name__icontains=value) | Q(description__icontains=value)

        return queryset.filter(qs_filter)


@register_filterset
class ZabbixHostFilterSet(PrimaryModelFilterSet):
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    server = django_filters.ModelMultipleChoiceFilter(
        field_name="server__name",
        queryset=ZabbixServer.objects.all(),
        to_field_name="name",
        label=_("Server (Name)"),
    )
    group_id = django_filters.ModelMultipleChoiceFilter(
        field_name='groups',
        queryset=ZabbixHostGroup.objects.all(),
        label=_('Host Group (ID)'),
    )
    group_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="groups__zid",
        queryset=ZabbixHostGroup.objects.all(),
        to_field_name="zid",
        label=_("Host Group (Zabbix ID)"),
    )
    group = django_filters.ModelMultipleChoiceFilter(
        field_name="groups__name",
        queryset=ZabbixHostGroup.objects.all(),
        to_field_name="name",
        label=_("Host Group (Name)"),
    )
    proxy_id = django_filters.ModelMultipleChoiceFilter(
        field_name='proxy',
        queryset=ZabbixProxy.objects.all(),
        label=_('Proxy (ID)'),
    )
    proxy_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="proxy__zid",
        queryset=ZabbixProxy.objects.all(),
        to_field_name="zid",
        label=_("Proxy (Zabbix ID)"),
    )
    proxy = django_filters.ModelMultipleChoiceFilter(
        field_name="proxy__name",
        queryset=ZabbixProxy.objects.all(),
        to_field_name="name",
        label=_("Proxy (Name)"),
    )
    proxy_group_id = django_filters.ModelMultipleChoiceFilter(
        field_name='proxy_group',
        queryset=ZabbixProxyGroup.objects.all(),
        label=_('Proxy Group (ID)'),
    )
    proxy_group_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="proxy_group__zid",
        queryset=ZabbixProxyGroup.objects.all(),
        to_field_name="zid",
        label=_("Proxy Group (Zabbix ID)"),
    )
    proxy_group = django_filters.ModelMultipleChoiceFilter(
        field_name="proxy_group__name",
        queryset=ZabbixProxyGroup.objects.all(),
        to_field_name="name",
        label=_("Proxy Group (Name)"),
    )
    template_id = django_filters.ModelMultipleChoiceFilter(
        field_name='templates',
        queryset=ZabbixTemplate.objects.all(),
        label=_('Template (ID)'),
    )
    template_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="templates__zid",
        queryset=ZabbixTemplate.objects.all(),
        to_field_name="zid",
        label=_("Template (Zabbix ID)"),
    )
    template = django_filters.ModelMultipleChoiceFilter(
        field_name="templates__name",
        queryset=ZabbixTemplate.objects.all(),
        to_field_name="name",
        label=_("Template (Name)"),
    )
    status = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostStatusChoices,
    )
    host_template_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host_template',
        queryset=ZabbixHostTemplate.objects.all(),
        label=_('Host Template (ID)'),
    )
    rule_id = django_filters.ModelMultipleChoiceFilter(
        field_name='rule_matches__rule',
        queryset=ZabbixRule.objects.all(),
        distinct=True,
        label=_('Rule (ID)'),
    )
    assigned_object_type = ContentTypeFilter()
    assigned_object_type_id = django_filters.ModelMultipleChoiceFilter(
        queryset=ContentType.objects.filter(ZABBIX_ASSIGNMENT_MODELS),
        field_name='assigned_object_type',
        label=_('Assigned Object Type (ID)'),
    )
    pending = django_filters.BooleanFilter(
        method='filter_pending',
        label=_('Has pending changes'),
    )

    class Meta:
        model = ZabbixHost
        fields = [
            'id',
            'q',
            'zid',
            'status',
            'assigned_object_type',
            'assigned_object_id',
            'last_synced',
            'discovered',
            'group_id',
            'group_zid',
            'group',
            'server_id',
            'server',
            'proxy_id',
            'proxy_zid',
            'proxy',
            'proxy_group_id',
            'proxy_group_zid',
            'proxy_group',
            'template_id',
            'template_zid',
            'template',
            'host_template_id',
            'rule_id',
        ]

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(devices__name__icontains=value)
            | Q(virtual_machines__name__icontains=value)
            | Q(vdcs__name__icontains=value)
            | Q(virtual_chassis__name__icontains=value)
            | Q(description__icontains=value)
        ).distinct()

    def filter_pending(self, queryset, name, value):
        if value is None:
            return queryset
        q = ZabbixHost.pending_changes_q()
        return queryset.filter(q).distinct() if value else queryset.exclude(q)


@register_filterset
class ZabbixHostInterfaceFilterSet(PrimaryModelFilterSet):
    host_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host',
        queryset=ZabbixHost.objects.all(),
        label=_('Host (ID)'),
    )
    host_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="host__zid",
        queryset=ZabbixHost.objects.all(),
        to_field_name="zid",
        label=_("Host (Zabbix ID)"),
    )
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host__server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    ip_id = django_filters.ModelMultipleChoiceFilter(
        field_name='ip',
        queryset=IPAddress.objects.all(),
        label=_('IP Address (ID)'),
    )
    interface_template_id = django_filters.ModelMultipleChoiceFilter(
        field_name='interface_template',
        queryset=ZabbixInterfaceTemplate.objects.all(),
        label=_('Interface Template (ID)'),
    )
    type = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceTypeChoices,
    )
    connection = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceConnectionChoices,
    )

    class Meta:
        model = ZabbixHostInterface
        fields = [
            'id',
            'q',
            'zid',
            'type',
            'main',
            'connection',
            'dns',
            'port',
        ]

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset

        qs_filter = Q(ip__address__istartswith=value)
        qs_filter |= Q(dns__icontains=value)

        return queryset.filter(qs_filter)


@register_filterset
class ZabbixHostMacroFilterSet(PrimaryModelFilterSet):
    host_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host',
        queryset=ZabbixHost.objects.all(),
        label=_('Host (ID)'),
    )
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='host__server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    rule_id = django_filters.ModelMultipleChoiceFilter(
        field_name='rule',
        queryset=ZabbixRule.objects.all(),
        label=_('Rule (ID)'),
    )
    managed = django_filters.BooleanFilter(
        field_name='rule',
        lookup_expr='isnull',
        exclude=True,
        label=_('Managed by a rule'),
    )
    type = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostMacroTypeChoices,
    )

    class Meta:
        model = ZabbixHostMacro
        fields = ['id', 'q', 'zid', 'macro', 'description']

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(Q(macro__icontains=value) | Q(description__icontains=value))


@register_filterset
class ZabbixHostInterfaceSNMPFilterSet(NetBoxModelFilterSet):
    interface_id = django_filters.ModelMultipleChoiceFilter(
        field_name='interface',
        queryset=ZabbixHostInterface.objects.all(),
        label=_('Host Interface (ID)'),
    )
    interface_zid = django_filters.ModelMultipleChoiceFilter(
        field_name="interface__zid",
        queryset=ZabbixHostInterface.objects.all(),
        to_field_name="zid",
        label=_("Host Interface (Zabbix ID)"),
    )
    host_id = django_filters.ModelMultipleChoiceFilter(
        field_name='interface__host',
        queryset=ZabbixHost.objects.all(),
        label=_('Host (ID)'),
    )
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='interface__host__server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    version = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
    )
    security_level = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceSNMPSecurityChoices,
    )
    auth_protocol = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceSNMPAuthProtocolChoices,
    )
    priv_protocol = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceSNMPPrivacyProtocolChoices,
    )

    class Meta:
        model = ZabbixHostInterfaceSNMP
        fields = ['id', 'q', 'version', 'bulk', 'max_repetitions', 'context_name', 'security_name', 'security_level']

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(interface__dns__icontains=value)
            | Q(interface__ip__address__istartswith=value)
            | Q(context_name__icontains=value)
            | Q(security_name__icontains=value)
        )


def _criteria_filters():
    """
    Build "<criterion>_id" filters (e.g. site_id, match_tag_id) for the match criteria of host/interface templates.
    """
    filters = {}
    for field, _lookups, _nested in MATCH_CRITERIA:
        name = f'{field[:-1] if field.endswith("s") else field}_id'
        filters[name] = field
    return filters


class MatchCriteriaFilterSetMixin(django_filters.FilterSet):

    @classmethod
    def get_filters(cls):
        filters = super().get_filters()
        model = cls._meta.model
        if model is None:
            return filters
        for name, field in _criteria_filters().items():
            if name not in filters:
                filters[name] = django_filters.ModelMultipleChoiceFilter(
                    field_name=field,
                    queryset=model._meta.get_field(field).related_model.objects.all(),
                    label=_('{name} (ID)').format(name=model._meta.get_field(field).verbose_name),
                )
        return filters


@register_filterset
class ZabbixHostTemplateFilterSet(MatchCriteriaFilterSetMixin, PrimaryModelFilterSet):
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    template_id = django_filters.ModelMultipleChoiceFilter(
        field_name='templates',
        queryset=ZabbixTemplate.objects.all(),
        label=_('Template (ID)'),
    )
    group_id = django_filters.ModelMultipleChoiceFilter(
        field_name='groups',
        queryset=ZabbixHostGroup.objects.all(),
        label=_('Host Group (ID)'),
    )
    proxy_id = django_filters.ModelMultipleChoiceFilter(
        field_name='proxy',
        queryset=ZabbixProxy.objects.all(),
        label=_('Proxy (ID)'),
    )
    proxy_group_id = django_filters.ModelMultipleChoiceFilter(
        field_name='proxy_group',
        queryset=ZabbixProxyGroup.objects.all(),
        label=_('Proxy Group (ID)'),
    )

    class Meta:
        model = ZabbixHostTemplate
        fields = ['id', 'q', 'name', 'managed', 'description']

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(description__icontains=value)
        )


@register_filterset
class ZabbixInterfaceTemplateFilterSet(MatchCriteriaFilterSetMixin, PrimaryModelFilterSet):
    type = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceTypeChoices,
    )
    connection = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceConnectionChoices,
    )
    snmp_version = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostInterfaceSNMPVersionChoices,
    )

    class Meta:
        model = ZabbixInterfaceTemplate
        fields = ['id', 'q', 'name', 'enabled', 'port', 'snmp_version', 'description']

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(description__icontains=value)
        )
