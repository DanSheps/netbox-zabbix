from django import forms
from django.utils.translation import gettext as _

from netbox.forms import PrimaryModelFilterSetForm
from utilities.forms import BOOLEAN_WITH_BLANK_CHOICES
from utilities.forms.fields import DynamicModelMultipleChoiceField, TagFilterField
from utilities.forms.rendering import FieldSet

from netbox_zabbix.models import ZabbixServer, ZabbixProxy, ZabbixProxyGroup

__all__ = (
    'ZabbixServerFilterForm',
    'ZabbixProxyGroupFilterForm',
    'ZabbixProxyFilterForm',
)


class ZabbixServerFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixServer
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('enabled', 'validate_certificates', name=_('Attributes')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    enabled = forms.NullBooleanField(
        required=False,
        label=_('Enabled'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    validate_certificates = forms.NullBooleanField(
        required=False,
        label=_('Validate SSL Certificates'),
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    tag = TagFilterField(model)


class ZabbixProxyGroupFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixProxyGroup
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', name=_('Attributes')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    tag = TagFilterField(model)


class ZabbixProxyFilterForm(PrimaryModelFilterSetForm):
    model = ZabbixProxy
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('server_id', 'group_id', name=_('Attributes')),
        FieldSet('owner_group_id', 'owner_id', name=_('Ownership')),
    )

    server_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Server'),
    )
    group_id = DynamicModelMultipleChoiceField(
        queryset=ZabbixProxyGroup.objects.all(),
        required=False,
        selector=True,
        query_params={'server_id': '$server_id'},
        label=_('Proxy Group'),
    )
    tag = TagFilterField(model)
