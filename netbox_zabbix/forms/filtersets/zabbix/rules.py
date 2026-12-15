from django import forms
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _

from netbox.forms import PrimaryModelFilterSetForm
from utilities.forms import BOOLEAN_WITH_BLANK_CHOICES
from utilities.forms.fields import (
    ContentTypeMultipleChoiceField,
    DynamicModelMultipleChoiceField,
    TagFilterField,
)
from utilities.forms.rendering import FieldSet

from netbox_zabbix.choices import ZabbixHostMacroTypeChoices
from netbox_zabbix.models import *
from netbox_zabbix.models.zabbix.rules import ZABBIX_RULE_OBJECT_TYPES

__all__ = (
    'ZabbixHostMacroFilterForm',
    'ZabbixRuleFilterForm',
)


class ZabbixHostMacroFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixHostMacro
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'host_id', 'type', name=_('Attributes')),
        FieldSet('managed', 'rule_id', name=_('Rules')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    host_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Host'),
    )
    type = forms.MultipleChoiceField(
        choices=ZabbixHostMacroTypeChoices,
        required=False,
        label=_('Type'),
    )
    managed = forms.NullBooleanField(
        required=False,
        label=_('Managed by a rule'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    rule_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixRule.objects.all(),
        required=False,
        selector=True,
        label=_('Rule'),
    )
    tag = TagFilterField(model)


class ZabbixRuleFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixRule
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('enabled', 'object_type_id', 'server_id', 'match_discovered', name=_('Scope')),
        FieldSet('macro_type', 'template_id', 'group_id', name=_('Assignment')),
        FieldSet('host_id', name=_('Matches')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    enabled = forms.NullBooleanField(
        required=False,
        label=_('Enabled'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    object_type_id = ContentTypeMultipleChoiceField(
        queryset=ContentType.objects.filter(ZABBIX_RULE_OBJECT_TYPES),
        required=False,
        label=_('Object Type'),
    )
    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    match_discovered = forms.NullBooleanField(
        required=False,
        label=_('Matches discovered hosts'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    macro_type = forms.MultipleChoiceField(
        choices=ZabbixHostMacroTypeChoices,
        required=False,
        label=_('Macro Type'),
    )
    template_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixTemplate.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Template'),
    )
    group_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostGroup.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Host Group'),
    )
    host_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=False,
        selector=True,
        label=_('Matched Host'),
    )
    tag = TagFilterField(model)
