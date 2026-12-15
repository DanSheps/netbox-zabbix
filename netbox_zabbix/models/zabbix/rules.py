from django.apps import apps
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from extras.conditions import ConditionSet
from netbox.models import JobsMixin, PrimaryModel
from utilities.jinja2 import validate_jinja2_syntax

from netbox_zabbix.choices.zabbix import ZabbixHostMacroTypeChoices
from netbox_zabbix.models.zabbix.host import MACRO_RE
from netbox_zabbix.models.zabbix.server import ZabbixServer

__all__ = (
    'DISCOVERED_CONFLICT_MESSAGE',
    'RULE_OBJECT_MODELS',
    'ZABBIX_RULE_OBJECT_TYPES',
    'ZabbixRule',
    'ZabbixRuleMatch',
    'get_model_at_path',
    'get_rule_host_paths',
    'get_rule_models',
    'is_template',
)


# Models rules can be evaluated against, mapped to the lookups which lead from such an object to the device, virtual
# device context, virtual chassis or virtual machine whose Zabbix hosts the rule applies to ('' is the object itself)
RULE_OBJECT_MODELS = {
    'dcim.device': ('',),
    'dcim.virtualdevicecontext': ('',),
    'dcim.virtualchassis': ('',),
    'virtualization.virtualmachine': ('',),
    'dcim.interface': ('device', 'device__virtual_chassis'),
    'dcim.module': ('device', 'device__virtual_chassis'),
    'virtualization.vminterface': ('virtual_machine',),
}

ZABBIX_RULE_OBJECT_TYPES = Q()
for _label in RULE_OBJECT_MODELS:
    _app_label, _model = _label.split('.')
    ZABBIX_RULE_OBJECT_TYPES |= Q(app_label=_app_label, model=_model)

DISCOVERED_CONFLICT_MESSAGE = gettext_lazy(
    'Cannot be set on a rule which matches discovered hosts; Zabbix manages this for discovered hosts.'
)


def get_rule_host_paths(model):
    """
    Return the host lookups for a model (see RULE_OBJECT_MODELS), or an empty tuple if rules do not support it.
    """
    return RULE_OBJECT_MODELS.get(model._meta.label_lower, ())


def is_template(value):
    """
    True if the value contains Jinja2 template syntax.
    """
    return any(token in (value or '') for token in ('{{', '{%', '{#'))


class ZabbixRule(JobsMixin, PrimaryModel):
    """
    Apply a macro, templates and/or host groups to the Zabbix hosts of NetBox objects which match a set of
    conditions, and remove them again once the objects no longer match.
    """
    name = models.CharField(
        max_length=255,
        verbose_name=_('Name'),
    )
    enabled = models.BooleanField(
        verbose_name=_('Enabled'),
        default=True,
        help_text=_('If unchecked, this rule is ignored and everything it applied is removed.'),
    )
    server = models.ForeignKey(
        to=ZabbixServer,
        on_delete=models.CASCADE,
        related_name='rules',
        verbose_name=_('Zabbix Server'),
        help_text=_('Limit the rule to hosts on this server. Required to apply templates or host groups.'),
        blank=True,
        null=True,
    )
    object_type = models.ForeignKey(
        to=ContentType,
        on_delete=models.CASCADE,
        limit_choices_to=ZABBIX_RULE_OBJECT_TYPES,
        related_name='+',
        verbose_name=_('Object Type'),
        help_text=_('The type of NetBox object the conditions are evaluated against'),
    )
    conditions = models.JSONField(
        verbose_name=_('Conditions'),
        help_text=_(
            'A set of conditions evaluated against the REST API representation of the object, using the same '
            'syntax as event rules. Leave empty to match all objects of the selected type.'
        ),
        blank=True,
        null=True,
    )
    match_discovered = models.BooleanField(
        verbose_name=_('Match Discovered Hosts'),
        default=False,
        help_text=_(
            'Also apply the rule to discovered hosts. Templates and host groups cannot be applied to discovered hosts.'
        ),
    )
    weight = models.PositiveSmallIntegerField(
        verbose_name=_('Weight'),
        default=100,
        help_text=_('When rules set the same macro on a host, the rule with the lowest weight wins'),
    )

    # Macro
    macro = models.CharField(
        max_length=255,
        verbose_name=_('Macro'),
        help_text=_('Macro name, e.g. {$IF.MONITOR:"{{ object.name }}"}. Jinja2 templates are rendered with the '
                    'matching object as "object".'),
        blank=True,
    )
    macro_value = models.TextField(
        verbose_name=_('Macro Value'),
        help_text=_('Jinja2 templates are rendered with the matching object as "object"'),
        blank=True,
    )
    macro_type = models.CharField(
        choices=ZabbixHostMacroTypeChoices,
        max_length=10,
        default=ZabbixHostMacroTypeChoices.TEXT,
        verbose_name=_('Macro Type'),
    )

    # Templates & host groups
    templates = models.ManyToManyField(
        to='netbox_zabbix.ZabbixTemplate',
        related_name='rules',
        verbose_name=_('Templates'),
        blank=True,
    )
    groups = models.ManyToManyField(
        to='netbox_zabbix.ZabbixHostGroup',
        related_name='rules',
        verbose_name=_('Host Groups'),
        blank=True,
    )

    clone_fields = (
        'enabled', 'server', 'object_type', 'conditions', 'match_discovered', 'weight', 'macro', 'macro_value',
        'macro_type', 'templates', 'groups',
    )

    # Fields which cannot be set on rules matching discovered hosts, as Zabbix manages them from the host prototype
    DISCOVERED_EXCLUDED_FIELDS = ('templates', 'groups')

    class Meta:
        ordering = ('weight', 'name', 'id')
        verbose_name = 'Rule'
        verbose_name_plural = 'Rules'
        constraints = [
            models.UniqueConstraint(
                fields=('name',),
                name='%(app_label)s_%(class)s_name_unique',
            ),
        ]

    def __str__(self):
        return f'{self.name}'

    @property
    def rank(self):
        """
        Sort key used to resolve conflicts between rules: the lowest rank wins.
        """
        return (self.weight, self.name, self.pk or 0)

    @property
    def model(self):
        return self.object_type.model_class() if self.object_type_id else None

    @classmethod
    def get_discovered_conflicts(cls, values):
        """
        Return the fields of DISCOVERED_EXCLUDED_FIELDS which are set in `values` (a mapping of field names to values;
        fields missing from it are not checked), and so prevent a rule from matching discovered hosts.
        """
        return [name for name in cls.DISCOVERED_EXCLUDED_FIELDS if values.get(name)]

    @classmethod
    def get_discovered_excluded_m2m_fields(cls):
        """
        Return the many-to-many fields of DISCOVERED_EXCLUDED_FIELDS. They are saved after the rule itself, so forms
        and serializers validate them rather than clean().
        """
        return tuple(name for name in cls.DISCOVERED_EXCLUDED_FIELDS if cls._meta.get_field(name).many_to_many)

    def clean(self):
        super().clean()
        errors = {}

        if self.match_discovered:
            values = {
                name: getattr(self, name)
                for name in self.DISCOVERED_EXCLUDED_FIELDS
                if name not in self.get_discovered_excluded_m2m_fields()
            }
            for name in self.get_discovered_conflicts(values):
                errors[name] = DISCOVERED_CONFLICT_MESSAGE

        if self.object_type_id and not get_rule_host_paths(self.object_type.model_class()):
            errors['object_type'] = _('Rules cannot be applied to this object type.')

        if self.conditions:
            try:
                ConditionSet(self.conditions)
            except (ValueError, TypeError) as e:
                errors['conditions'] = e

        if self.macro:
            if is_template(self.macro):
                try:
                    validate_jinja2_syntax(self.macro)
                except ValidationError as e:
                    errors['macro'] = e.messages
            elif not MACRO_RE.match(self.macro):
                errors['macro'] = _('Invalid macro name. Use {$NAME} or {$NAME:context}, where NAME consists of '
                                    'uppercase letters, digits, underscores and dots.')
        if self.macro_value and is_template(self.macro_value):
            try:
                validate_jinja2_syntax(self.macro_value)
            except ValidationError as e:
                errors['macro_value'] = e.messages
        if self.macro_value and not self.macro:
            errors['macro'] = _('A macro name is required when a value is set.')

        if errors:
            raise ValidationError(errors)


class ZabbixRuleMatch(models.Model):
    """
    Records what a rule applied to a host on behalf of a matching object, so that it can be removed again (and only
    that) once the object no longer matches. Templates and host groups the host already had are not recorded.
    """
    rule = models.ForeignKey(
        to=ZabbixRule,
        on_delete=models.CASCADE,
        related_name='matches',
    )
    host = models.ForeignKey(
        to='netbox_zabbix.ZabbixHost',
        on_delete=models.CASCADE,
        related_name='rule_matches',
    )
    object_type = models.ForeignKey(
        to=ContentType,
        on_delete=models.CASCADE,
        related_name='+',
    )
    object_id = models.PositiveBigIntegerField()
    object = GenericForeignKey(ct_field='object_type', fk_field='object_id')
    macro = models.ForeignKey(
        to='netbox_zabbix.ZabbixHostMacro',
        on_delete=models.SET_NULL,
        related_name='rule_matches',
        blank=True,
        null=True,
    )
    templates = models.ManyToManyField(
        to='netbox_zabbix.ZabbixTemplate',
        related_name='+',
        blank=True,
    )
    groups = models.ManyToManyField(
        to='netbox_zabbix.ZabbixHostGroup',
        related_name='+',
        blank=True,
    )
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('rule', 'host', 'object_type', 'object_id')
        verbose_name = 'Rule Match'
        verbose_name_plural = 'Rule Matches'
        constraints = [
            models.UniqueConstraint(
                fields=('rule', 'host', 'object_type', 'object_id'),
                name='%(app_label)s_%(class)s_unique',
            ),
        ]
        indexes = [
            models.Index(fields=('object_type', 'object_id')),
        ]

    def __str__(self):
        return f'{self.rule}: {self.host} ({self.object_type.model}:{self.object_id})'


def get_model_at_path(model, path):
    """
    Return the model reached by following a lookup path (e.g. 'device__virtual_chassis') from a model.
    """
    for name in filter(None, path.split('__')):
        model = model._meta.get_field(name).related_model
    return model


def get_rule_models():
    return [apps.get_model(label) for label in RULE_OBJECT_MODELS]
