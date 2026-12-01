from django import forms
from django.utils.translation import gettext_lazy as _

from netbox.forms import PrimaryModelBulkEditForm
from netbox_zabbix.choices import ZabbixHostStatusChoices
from utilities.forms import add_blank_choice
from utilities.forms.fields import DynamicModelChoiceField
from utilities.forms.rendering import FieldSet
from utilities.forms.widgets import BulkEditNullBooleanSelect

from netbox_zabbix.models import ZabbixHostGroup, ZabbixHost, ZabbixHostInterface

__all__ = ('ZabbixHostGroupBulkEditForm', 'ZabbixHostBulkEditForm', 'ZabbixHostInterfaceBulkEditForm',)


class ZabbixHostGroupBulkEditForm(PrimaryModelBulkEditForm):
    # TODO: add server

    model = ZabbixHostGroup
    fieldsets = (
        FieldSet(
            'description',
        ),
    )
    nullable_fields = ('description', 'comments', 'tags',)


class ZabbixHostBulkEditForm(PrimaryModelBulkEditForm):
    status = forms.ChoiceField(
        choices=add_blank_choice(ZabbixHostStatusChoices),
        required=False,
        label=_('Status'),
    )

    model = ZabbixHost
    fieldsets = (
        FieldSet(
            'status',
            'description',
        ),
    )
    nullable_fields = ('description', 'comments', 'tags', )


class ZabbixHostInterfaceBulkEditForm(PrimaryModelBulkEditForm):

    model = ZabbixHostInterface
    fieldsets = (
        FieldSet(
            'description',
        ),
    )
    nullable_fields = ('description', 'comments', 'tags', )
