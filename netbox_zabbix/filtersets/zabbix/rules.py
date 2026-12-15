import django_filters
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils.translation import gettext as _

from netbox.filtersets import PrimaryModelFilterSet
from utilities.filters import ContentTypeFilter
from utilities.filtersets import register_filterset

from netbox_zabbix.choices import ZabbixHostMacroTypeChoices
from netbox_zabbix.models import *
from netbox_zabbix.models.zabbix.rules import ZABBIX_RULE_OBJECT_TYPES

__all__ = ('ZabbixRuleFilterSet',)


@register_filterset
class ZabbixRuleFilterSet(PrimaryModelFilterSet):
    server_id = django_filters.ModelMultipleChoiceFilter(
        field_name='server',
        queryset=ZabbixServer.objects.all(),
        label=_('Server (ID)'),
    )
    object_type = ContentTypeFilter()
    object_type_id = django_filters.ModelMultipleChoiceFilter(
        queryset=ContentType.objects.filter(ZABBIX_RULE_OBJECT_TYPES),
        field_name='object_type',
        label=_('Object Type (ID)'),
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
    host_id = django_filters.ModelMultipleChoiceFilter(
        field_name='matches__host',
        queryset=ZabbixHost.objects.all(),
        distinct=True,
        label=_('Matched Host (ID)'),
    )
    macro_type = django_filters.MultipleChoiceFilter(
        choices=ZabbixHostMacroTypeChoices,
    )

    class Meta:
        model = ZabbixRule
        fields = ['id', 'q', 'name', 'enabled', 'match_discovered', 'weight', 'macro', 'description']

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(macro__icontains=value) | Q(description__icontains=value)
        )
