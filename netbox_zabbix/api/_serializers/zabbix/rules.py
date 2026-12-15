from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext as _
from rest_framework import serializers

from netbox.api.fields import ChoiceField, ContentTypeField
from netbox.api.serializers import PrimaryModelSerializer

from netbox_zabbix.api._serializers.zabbix.host import ZabbixHostGroupSerializer, ZabbixHostSerializer
from netbox_zabbix.api._serializers.zabbix.server import ZabbixServerSerializer
from netbox_zabbix.api._serializers.zabbix.template import ZabbixTemplateSerializer
from netbox_zabbix.choices import ZabbixHostMacroTypeChoices
from netbox_zabbix.models import ZabbixHostMacro, ZabbixRule
from netbox_zabbix.models.zabbix.rules import DISCOVERED_CONFLICT_MESSAGE, ZABBIX_RULE_OBJECT_TYPES

__all__ = (
    'ZabbixHostMacroSerializer',
    'ZabbixRuleSerializer',
)


class ZabbixRuleSerializer(PrimaryModelSerializer):
    server = ZabbixServerSerializer(nested=True, required=False, allow_null=True)
    object_type = ContentTypeField(
        queryset=ContentType.objects.filter(ZABBIX_RULE_OBJECT_TYPES),
    )
    macro_type = ChoiceField(choices=ZabbixHostMacroTypeChoices, required=False)
    templates = ZabbixTemplateSerializer(many=True, nested=True, required=False)
    groups = ZabbixHostGroupSerializer(many=True, nested=True, required=False)

    class Meta:
        model = ZabbixRule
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
            'match_discovered',
            'macro',
            'macro_value',
            'macro_type',
            'templates',
            'groups',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name')

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if 'macro_value' in data and instance.macro_type == ZabbixHostMacroTypeChoices.SECRET:
            data['macro_value'] = None
        return data

    def validate(self, data):
        server = data.get('server', getattr(self.instance, 'server', None))
        templates = data.get('templates')
        if templates is None:
            templates = list(self.instance.templates.all()) if self.instance else []
        groups = data.get('groups')
        if groups is None:
            groups = list(self.instance.groups.all()) if self.instance else []

        if (templates or groups) and server is None:
            raise serializers.ValidationError({
                'server': _('A Zabbix server is required to apply templates or host groups.'),
            })
        errors = {}
        if server is not None:
            if any(template.server_id != server.pk for template in templates):
                errors['templates'] = _('All templates must belong to the selected Zabbix server.')
            if any(group.server_id != server.pk for group in groups):
                errors['groups'] = _('All host groups must belong to the selected Zabbix server.')
        if errors:
            raise serializers.ValidationError(errors)

        match_discovered = data.get('match_discovered', getattr(self.instance, 'match_discovered', False))
        if match_discovered:
            values = {}
            for name in ZabbixRule.get_discovered_excluded_m2m_fields():
                value = data.get(name)
                if value is None:
                    value = list(getattr(self.instance, name).all()) if self.instance else []
                values[name] = value
            conflicts = ZabbixRule.get_discovered_conflicts(values)
            if conflicts:
                raise serializers.ValidationError({name: DISCOVERED_CONFLICT_MESSAGE for name in conflicts})
        return super().validate(data)


class ZabbixHostMacroSerializer(PrimaryModelSerializer):
    host = ZabbixHostSerializer(nested=True)
    type = ChoiceField(choices=ZabbixHostMacroTypeChoices, required=False)
    rule = ZabbixRuleSerializer(nested=True, read_only=True)

    class Meta:
        model = ZabbixHostMacro
        fields = (
            'id',
            'url',
            'display',
            'host',
            'zid',
            'macro',
            'value',
            'type',
            'rule',
            'description',
            'owner',
            'comments',
            'tags',
            'custom_fields',
            'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'macro')
        read_only_fields = ('zid',)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Never disclose the values of secret macros
        if 'value' in data and getattr(instance, 'type', None) == ZabbixHostMacroTypeChoices.SECRET:
            data['value'] = None
        return data
