from django.utils.translation import gettext as _

from netbox.forms import PrimaryModelFilterSetForm
from utilities.forms.fields import DynamicModelMultipleChoiceField, TagFilterField
from utilities.forms.rendering import FieldSet

from netbox_zabbix.models import *

__all__ = ('ZabbixTemplateFilterForm',)


class ZabbixTemplateFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixTemplate
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'host_template_id', 'rule_id', name=_('Attributes')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    host_template_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostTemplate.objects.all(),
        required=False,
        selector=True,
        label=_('Host Template'),
    )
    rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixRule.objects.all(),
        required=False,
        selector=True,
        label=_('Rule'),
    )
    tag = TagFilterField(model)
