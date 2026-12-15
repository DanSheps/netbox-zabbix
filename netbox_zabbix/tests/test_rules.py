"""
Database-free tests for host macros and the rules engine's helpers.
"""
from types import SimpleNamespace
from unittest import mock

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from dcim.models import Device, Interface, VirtualChassis
from virtualization.models import VirtualMachine, VMInterface

from netbox_zabbix.choices import ZabbixHostMacroTypeChoices
from netbox_zabbix.jobs.rules import ApplyZabbixRulesMixin, get_child_lookups, rule_description
from netbox_zabbix.jobs.sync_push import DELETE_ID_PARAMETERS, PushZabbixHostsMixin
from netbox_zabbix.models import ZabbixHostMacro, ZabbixRule
from netbox_zabbix.models.zabbix.host import MACRO_RE
from netbox_zabbix.models.zabbix.rules import get_model_at_path, get_rule_host_paths, get_rule_models, is_template

LAG_MEMBER_CONDITIONS = {
    'and': [
        {'attr': 'lag', 'value': None, 'negate': True},
        {'attr': 'cable', 'value': None, 'negate': True},
    ]
}


def evaluate_conditions(conditions, data):
    engine = ApplyZabbixRulesMixin()
    engine.logger = mock.Mock()
    return engine.evaluate_conditions(conditions, data)


class MacroNameTests(SimpleTestCase):

    def test_valid_names(self):
        for name in ('{$SNMP_COMMUNITY}', '{$IF.MONITOR}', '{$IF.MONITOR:"Gi1/0/1"}', '{$A1:regex:"^eth"}'):
            self.assertTrue(MACRO_RE.match(name), name)

    def test_invalid_names(self):
        for name in ('', '$FOO', '{FOO}', '{$foo}', '{$FOO', '{$FOO-BAR}', ' {$FOO}'):
            self.assertFalse(MACRO_RE.match(name), name)


class IsTemplateTests(SimpleTestCase):

    def test_detection(self):
        self.assertTrue(is_template('{$IF:"{{ object.name }}"}'))
        self.assertTrue(is_template('{% if object.lag %}1{% endif %}'))
        self.assertTrue(is_template('{# comment #}'))
        self.assertFalse(is_template('{$IF.MONITOR}'))
        self.assertFalse(is_template(''))
        self.assertFalse(is_template(None))


class EvaluateConditionsTests(SimpleTestCase):

    def test_empty_conditions_match_everything(self):
        self.assertTrue(evaluate_conditions(None, {}))
        self.assertTrue(evaluate_conditions({}, {'name': 'x'}))

    def test_lag_member_with_cable(self):
        self.assertTrue(evaluate_conditions(LAG_MEMBER_CONDITIONS, {'lag': {'id': 1}, 'cable': {'id': 2}}))

    def test_lag_member_out_of_scope(self):
        self.assertFalse(evaluate_conditions(LAG_MEMBER_CONDITIONS, {'lag': None, 'cable': {'id': 2}}))
        self.assertFalse(evaluate_conditions(LAG_MEMBER_CONDITIONS, {'lag': {'id': 1}, 'cable': None}))

    def test_device_type(self):
        conditions = {'attr': 'device_type.slug', 'value': 'c9300-48p'}
        self.assertTrue(evaluate_conditions(conditions, {'device_type': {'slug': 'c9300-48p'}}))
        self.assertFalse(evaluate_conditions(conditions, {'device_type': {'slug': 'c9200'}}))

    def test_missing_or_null_path_does_not_match(self):
        self.assertFalse(evaluate_conditions({'attr': 'missing', 'value': 1}, {}))
        self.assertFalse(evaluate_conditions({'attr': 'lag.id', 'value': 1}, {'lag': None}))


class BuildMacroTests(SimpleTestCase):

    def macro(self, **kwargs):
        defaults = {'macro': '{$FOO}', 'value': 'bar', 'type': ZabbixHostMacroTypeChoices.TEXT,
                    'description': '', 'comments': ''}
        return SimpleNamespace(**{**defaults, **kwargs})

    def test_text_macro(self):
        data = PushZabbixHostsMixin.build_macro(self.macro(description='desc'))
        self.assertEqual(data, {'macro': '{$FOO}', 'value': 'bar', 'type': '0', 'description': 'desc'})

    def test_empty_text_value_is_sent(self):
        self.assertEqual(PushZabbixHostsMixin.build_macro(self.macro(value=''))['value'], '')

    def test_secret_without_value_leaves_value_unchanged(self):
        data = PushZabbixHostsMixin.build_macro(self.macro(value='', type=ZabbixHostMacroTypeChoices.SECRET))
        self.assertNotIn('value', data)
        self.assertEqual(data['type'], ZabbixHostMacroTypeChoices.to_zabbix(ZabbixHostMacroTypeChoices.SECRET))

    def test_secret_with_value(self):
        data = PushZabbixHostsMixin.build_macro(self.macro(value='s3cr3t', type=ZabbixHostMacroTypeChoices.SECRET))
        self.assertEqual(data['value'], 's3cr3t')


class HostMacroModelTests(SimpleTestCase):

    def test_display_value_masks_secrets(self):
        self.assertEqual(ZabbixHostMacro(value='x', type=ZabbixHostMacroTypeChoices.SECRET).display_value, '********')
        self.assertEqual(ZabbixHostMacro(value='x', type=ZabbixHostMacroTypeChoices.TEXT).display_value, 'x')
        self.assertEqual(ZabbixHostMacro(value='', type=ZabbixHostMacroTypeChoices.SECRET).display_value, '')


class RuleCleanTests(SimpleTestCase):

    def setUp(self):
        # Skip the parent (custom field) validation, which requires the database
        parent = next(cls for cls in ZabbixRule.__mro__[1:] if 'clean' in cls.__dict__)
        config = SimpleNamespace(JINJA_FILTERS={}, JINJA_ENVIRONMENT_PARAMS=None)
        for patcher in (
            mock.patch.object(parent, 'clean', return_value=None),
            mock.patch('utilities.jinja2.get_config', return_value=config),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def rule(self, model='interface', app_label='dcim', **kwargs):
        rule = ZabbixRule(name='Test', **kwargs)
        rule.object_type = ContentType(id=1, app_label=app_label, model=model)
        return rule

    def assertErrors(self, rule, *fields):
        with self.assertRaises(ValidationError) as cm:
            rule.clean()
        self.assertEqual(set(cm.exception.message_dict), set(fields))

    def test_valid(self):
        self.rule(conditions=LAG_MEMBER_CONDITIONS, macro='{$IF.MONITOR:"{{ object.name }}"}', macro_value='1').clean()
        self.rule(model='device', macro='{$FOO}').clean()

    def test_unsupported_object_type(self):
        self.assertErrors(self.rule(model='site', macro='{$FOO}'), 'object_type')

    def test_invalid_conditions(self):
        self.assertErrors(self.rule(conditions={'foo': 'bar'}, macro='{$FOO}'), 'conditions')

    def test_invalid_macro_name(self):
        self.assertErrors(self.rule(macro='{$foo}'), 'macro')

    def test_invalid_jinja(self):
        self.assertErrors(self.rule(macro='{$FOO:"{{ object.name"}'), 'macro')
        self.assertErrors(self.rule(macro='{$FOO}', macro_value='{% if %}'), 'macro_value')

    def test_value_requires_macro(self):
        self.assertErrors(self.rule(macro_value='1'), 'macro')


class RulePathTests(SimpleTestCase):

    def test_rule_models(self):
        models = get_rule_models()
        for model in (Device, Interface, VirtualChassis, VirtualMachine, VMInterface):
            self.assertIn(model, models)

    def test_host_paths(self):
        self.assertEqual(get_rule_host_paths(Device), ('',))
        self.assertEqual(get_rule_host_paths(Interface), ('device', 'device__virtual_chassis'))
        self.assertEqual(get_rule_host_paths(ContentType), ())

    def test_model_at_path(self):
        self.assertIs(get_model_at_path(Interface, ''), Interface)
        self.assertIs(get_model_at_path(Interface, 'device'), Device)
        self.assertIs(get_model_at_path(Interface, 'device__virtual_chassis'), VirtualChassis)
        self.assertIs(get_model_at_path(VMInterface, 'virtual_machine'), VirtualMachine)

    def test_child_lookups(self):
        rule_models = get_rule_models()
        self.assertIn((Interface, 'device'), get_child_lookups(Device, rule_models))
        self.assertIn((Interface, 'device__virtual_chassis'), get_child_lookups(VirtualChassis, rule_models))
        self.assertIn((VMInterface, 'virtual_machine'), get_child_lookups(VirtualMachine, rule_models))
        self.assertEqual(get_child_lookups(Interface, rule_models), [])
        self.assertEqual(get_child_lookups(Device, [Device]), [])


class RuleHelperTests(SimpleTestCase):

    def test_rule_description(self):
        self.assertEqual(rule_description(SimpleNamespace(name='LAG')), 'Managed by NetBox rule: LAG')
        self.assertEqual(len(rule_description(SimpleNamespace(name='x' * 300))), 200)

    def test_delete_parameters(self):
        self.assertEqual(DELETE_ID_PARAMETERS['usermacro'], 'hostmacroids')
        self.assertEqual(DELETE_ID_PARAMETERS['hostinterface'], 'interfaceids')

    def test_rank(self):
        a = ZabbixRule(name='a', weight=100, pk=2)
        b = ZabbixRule(name='b', weight=50, pk=1)
        self.assertLess(b.rank, a.rank)
