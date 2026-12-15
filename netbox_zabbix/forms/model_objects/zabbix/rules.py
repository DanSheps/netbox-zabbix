from django import forms
from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _

from netbox.forms import PrimaryModelForm
from utilities.forms.fields import (
    CommentField,
    ContentTypeChoiceField,
    DynamicModelChoiceField,
    DynamicModelMultipleChoiceField,
    JSONField,
)
from utilities.forms.rendering import FieldSet

from netbox_zabbix.choices import ZabbixHostMacroTypeChoices
from netbox_zabbix.models import *
from netbox_zabbix.models.zabbix.rules import DISCOVERED_CONFLICT_MESSAGE, ZABBIX_RULE_OBJECT_TYPES

__all__ = (
    'ZabbixHostMacroForm',
    'ZabbixRuleForm',
)


class ZabbixHostMacroForm(PrimaryModelForm):
    host = DynamicModelChoiceField(
        queryset=ZabbixHost.objects.all(),
        required=True,
        selector=True,
        label=_('Host'),
    )
    type = forms.ChoiceField(
        choices=ZabbixHostMacroTypeChoices,
        initial=ZabbixHostMacroTypeChoices.TEXT,
        label=_('Type'),
    )
    comments = CommentField()

    fieldsets = (
        FieldSet('host', 'macro', 'type', 'value', 'description', 'tags'),
    )

    class Meta:
        model = ZabbixHostMacro
        fields = ('host', 'macro', 'type', 'value', 'description', 'comments', 'owner', 'tags')
        widgets = {
            'value': forms.Textarea(attrs={'rows': 2}),
        }
        help_texts = {
            'value': _('Zabbix does not return the values of secret macros; NetBox keeps the value set here.'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.rule_id:
            self.fields['macro'].help_text = _(
                'This macro is managed by rule "{rule}"; manual changes are overwritten when the rule is applied.'
            ).format(rule=self.instance.rule)


class ZabbixRuleForm(PrimaryModelForm):
    enabled = forms.BooleanField(required=False, initial=True, label=_('Enabled'))
    server = DynamicModelChoiceField(
        queryset=ZabbixServer.objects.all(),
        required=False,
        selector=True,
        label=_('Zabbix Server'),
        help_text=_('Limit the rule to hosts on this server. Required to apply templates or host groups.'),
    )
    object_type = ContentTypeChoiceField(
        queryset=ContentType.objects.filter(ZABBIX_RULE_OBJECT_TYPES),
        label=_('Object Type'),
        help_text=_('The type of NetBox object the conditions are evaluated against'),
    )
    conditions = JSONField(
        required=False,
        label=_('Conditions'),
        help_text=_(
            'Conditions in <a href="https://json.org/">JSON</a> format, using the same syntax as event rules and '
            'evaluated against the REST API representation of the object. E.g. '
            '<code>{"and": [{"attr": "lag", "value": null, "negate": true}, '
            '{"attr": "cable", "value": null, "negate": true}]}</code>. Leave empty to match all objects.'
        ),
    )
    match_discovered = forms.BooleanField(
        required=False,
        label=_('Match discovered hosts'),
        help_text=_(
            'Also apply the rule to discovered hosts. Templates and host groups cannot be applied to discovered hosts.'
        ),
    )
    macro_type = forms.ChoiceField(
        choices=ZabbixHostMacroTypeChoices,
        initial=ZabbixHostMacroTypeChoices.TEXT,
        label=_('Macro Type'),
    )
    templates = DynamicModelMultipleChoiceField(
        queryset=ZabbixTemplate.objects.all(),
        required=False,
        selector=True,
        label=_('Templates'),
        query_params={'server_id': '$server'},
    )
    groups = DynamicModelMultipleChoiceField(
        queryset=ZabbixHostGroup.objects.all(),
        required=False,
        selector=True,
        label=_('Host Groups'),
        query_params={'server_id': '$server'},
    )
    comments = CommentField()

    fieldsets = (
        FieldSet('name', 'enabled', 'weight', 'description', 'tags', name=_('Rule')),
        FieldSet('object_type', 'server', 'conditions', 'match_discovered', name=_('Scope')),
        FieldSet('macro', 'macro_value', 'macro_type', name=_('Macro')),
        FieldSet('templates', 'groups', name=_('Templates & Host Groups')),
    )

    class Meta:
        model = ZabbixRule
        fields = (
            'name',
            'enabled',
            'weight',
            'server',
            'object_type',
            'conditions',
            'match_discovered',
            'macro',
            'macro_value',
            'macro_type',
            'templates',
            'groups',
            'description',
            'comments',
            'owner',
            'tags',
        )
        widgets = {
            'macro_value': forms.Textarea(attrs={'rows': 2}),
        }

    def clean(self):
        super().clean()
        server = self.cleaned_data.get('server')
        templates = self.cleaned_data.get('templates') or []
        groups = self.cleaned_data.get('groups') or []
        if (templates or groups) and server is None:
            raise forms.ValidationError({
                'server': _('A Zabbix server is required to apply templates or host groups.'),
            })
        if server is not None:
            if any(template.server_id != server.pk for template in templates):
                self.add_error('templates', _('All templates must belong to the selected Zabbix server.'))
            if any(group.server_id != server.pk for group in groups):
                self.add_error('groups', _('All host groups must belong to the selected Zabbix server.'))
        if not (self.cleaned_data.get('macro') or templates or groups):
            raise forms.ValidationError(_('A rule must set a macro, templates and/or host groups.'))
        if self.cleaned_data.get('match_discovered'):
            values = {name: self.cleaned_data.get(name) for name in ZabbixRule.get_discovered_excluded_m2m_fields()}
            for name in ZabbixRule.get_discovered_conflicts(values):
                self.add_error(name, DISCOVERED_CONFLICT_MESSAGE)
        return self.cleaned_data
