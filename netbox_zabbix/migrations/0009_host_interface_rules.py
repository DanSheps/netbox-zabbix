import django.db.models.deletion
from django.db import migrations, models


HOST_RULE_OBJECT_TYPES = models.Q(
    models.Q(('app_label', 'dcim'), ('model', 'device')),
    models.Q(('app_label', 'dcim'), ('model', 'virtualdevicecontext')),
    models.Q(('app_label', 'dcim'), ('model', 'virtualchassis')),
    models.Q(('app_label', 'virtualization'), ('model', 'virtualmachine')),
    _connector='OR',
)

CRITERIA_FIELDS = (
    'regions', 'site_groups', 'sites', 'locations', 'device_types', 'roles', 'platforms', 'cluster_types',
    'cluster_groups', 'clusters', 'tenant_groups', 'tenants', 'match_tags',
)

# Model keys (content type model names) the former match criteria could select, with their display suffixes
MATCH_MODELS = (
    ('dcim', 'device', 'Devices'),
    ('virtualization', 'virtualmachine', 'Virtual Machines'),
)

# Criteria which only apply to devices
DEVICE_ONLY_CRITERIA = ('locations', 'device_types')


def _descendant_ids(queryset):
    """
    Return the IDs of the selected objects and all of their descendants. Historical models lack the MPTT API, so the
    tree is walked using the stored tree fields.
    """
    model = queryset.model
    field_names = {field.name for field in model._meta.get_fields()}
    ids = set()
    if not {'tree_id', 'lft', 'rght'} <= field_names:
        return set(queryset.values_list('pk', flat=True))
    for tree_id, lft, rght in queryset.values_list('tree_id', 'lft', 'rght'):
        ids |= set(
            model.objects.filter(tree_id=tree_id, lft__gte=lft, rght__lte=rght).values_list('pk', flat=True)
        )
    return ids


def criteria_to_conditions(apps, template, model_key):
    """
    Convert the match criteria of a host/interface template into the equivalent conditions for one model. The
    selections of related groupings (regions, cluster types, tenant groups, ...) are expanded into the IDs of the
    objects they contain at the time of the migration. Returns (populated, conditions); conditions is None when the
    template can never match the model.
    """
    Site = apps.get_model('dcim', 'Site')
    Cluster = apps.get_model('virtualization', 'Cluster')
    Tenant = apps.get_model('tenancy', 'Tenant')

    conditions = []
    populated = False

    def selected(field):
        return getattr(template, field).all()

    def add(attr, ids):
        conditions.append({'attr': attr, 'op': 'in', 'value': sorted(ids)})

    for field in CRITERIA_FIELDS:
        queryset = selected(field)
        if not queryset.exists():
            continue
        populated = True
        if model_key != 'device' and field in DEVICE_ONLY_CRITERIA:
            return populated, None

        if field == 'regions':
            add('site.id', Site.objects.filter(region_id__in=_descendant_ids(queryset)).values_list('pk', flat=True))
        elif field == 'site_groups':
            add('site.id', Site.objects.filter(group_id__in=_descendant_ids(queryset)).values_list('pk', flat=True))
        elif field == 'sites':
            add('site.id', queryset.values_list('pk', flat=True))
        elif field == 'locations':
            add('location.id', _descendant_ids(queryset))
        elif field == 'device_types':
            add('device_type.id', queryset.values_list('pk', flat=True))
        elif field == 'roles':
            add('role.id', _descendant_ids(queryset))
        elif field == 'platforms':
            add('platform.id', _descendant_ids(queryset))
        elif field == 'cluster_types':
            add('cluster.id', Cluster.objects.filter(type__in=queryset).values_list('pk', flat=True))
        elif field == 'cluster_groups':
            add('cluster.id', Cluster.objects.filter(group__in=queryset).values_list('pk', flat=True))
        elif field == 'clusters':
            add('cluster.id', queryset.values_list('pk', flat=True))
        elif field == 'tenant_groups':
            add('tenant.id', Tenant.objects.filter(group_id__in=_descendant_ids(queryset)).values_list('pk', flat=True))
        elif field == 'tenants':
            add('tenant.id', queryset.values_list('pk', flat=True))
        elif field == 'match_tags':
            conditions.append({
                'or': [
                    {'attr': 'tags.slug', 'op': 'contains', 'value': slug}
                    for slug in sorted(queryset.values_list('slug', flat=True))
                ]
            })

    if not populated:
        return False, None
    return True, {'and': conditions}


def _unique_name(model, name, exclude_pk=None):
    candidate = name[:255]
    counter = 2
    queryset = model.objects.exclude(pk=exclude_pk) if exclude_pk else model.objects.all()
    while queryset.filter(name=candidate).exists():
        suffix = f' ({counter})'
        candidate = f'{name[:255 - len(suffix)]}{suffix}'
        counter += 1
    return candidate


def convert_templates(apps, schema_editor, model_name, related_model_name, related_field, host_path):
    """
    Convert each template into one rule per model it can match. The template itself becomes the rule for the first
    such model; a copy is created for the second. The hosts/interfaces created by the template are reassigned to the
    rule for the type of object they belong to.
    """
    ContentType = apps.get_model('contenttypes', 'ContentType')
    TaggedItem = apps.get_model('extras', 'TaggedItem')
    Template = apps.get_model('netbox_zabbix', model_name)
    Related = apps.get_model('netbox_zabbix', related_model_name)
    template_type = ContentType.objects.get_or_create(app_label='netbox_zabbix', model=model_name.lower())[0]

    content_types = {
        model: ContentType.objects.get_or_create(app_label=app_label, model=model)[0]
        for app_label, model, _suffix in MATCH_MODELS
    }

    for template in Template.objects.all():
        variants = []
        for _app_label, model_key, suffix in MATCH_MODELS:
            _populated, conditions = criteria_to_conditions(apps, template, model_key)
            if conditions is not None:
                variants.append((model_key, suffix, conditions))

        if not variants:
            # The template matched nothing (it had no criteria, or criteria no model supports). Keep it as a disabled
            # device rule; enabling it as-is would match every device.
            template.object_type = content_types['device']
            template.conditions = None
            template.enabled = False
            template.name = _unique_name(Template, template.name, exclude_pk=template.pk)
            template.save()
            continue

        base_name = template.name
        multiple = len(variants) > 1
        for index, (model_key, suffix, conditions) in enumerate(variants):
            if index == 0:
                rule = template
            else:
                rule = Template.objects.get(pk=template.pk)
                rule.pk = None
                rule.id = None
                rule._state.adding = True
            rule.object_type = content_types[model_key]
            rule.conditions = conditions
            rule.name = base_name
            if multiple:
                rule.name = f'{base_name} ({suffix})'
            rule.name = _unique_name(Template, rule.name, exclude_pk=rule.pk)
            rule.save()
            if index:
                TaggedItem.objects.bulk_create([
                    TaggedItem(content_type=template_type, object_id=rule.pk, tag_id=tag_id)
                    for tag_id in TaggedItem.objects.filter(
                        content_type=template_type, object_id=template.pk
                    ).values_list('tag_id', flat=True)
                ])

            Related.objects.filter(
                **{related_field: template, f'{host_path}assigned_object_type': content_types[model_key]}
            ).update(**{related_field: rule})


def forwards(apps, schema_editor):
    ZabbixHostTemplate = apps.get_model('netbox_zabbix', 'ZabbixHostTemplate')
    ZabbixServer = apps.get_model('netbox_zabbix', 'ZabbixServer')

    # Host rules require a server: assign the only server, or remove host templates which never had one (they were
    # never applied)
    orphans = ZabbixHostTemplate.objects.filter(server__isnull=True)
    servers = list(ZabbixServer.objects.values_list('pk', flat=True))
    if len(servers) == 1:
        orphans.update(server_id=servers[0])
    else:
        for template in orphans:
            template.hosts.update(host_template=None)
            template.delete()

    convert_templates(apps, schema_editor, 'ZabbixHostTemplate', 'ZabbixHost', 'host_template', '')
    convert_templates(
        apps, schema_editor, 'ZabbixInterfaceTemplate', 'ZabbixHostInterface', 'interface_template', 'host__'
    )


class Migration(migrations.Migration):

    dependencies = [
        ('contenttypes', '0002_remove_content_type_name'),
        ('dcim', '0001_squashed'),
        ('extras', '0001_squashed'),
        ('netbox_zabbix', '0008_zabbixhost_discovered'),
        ('tenancy', '0001_squashed_0012'),
        ('virtualization', '0001_squashed_0022'),
    ]

    operations = [
        # New matching fields (object_type temporarily nullable until populated)
        migrations.AddField(
            model_name='zabbixhosttemplate',
            name='object_type',
            field=models.ForeignKey(
                limit_choices_to=HOST_RULE_OBJECT_TYPES,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='+',
                to='contenttypes.contenttype',
            ),
        ),
        migrations.AddField(
            model_name='zabbixhosttemplate',
            name='conditions',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='zabbixhosttemplate',
            name='weight',
            field=models.PositiveSmallIntegerField(default=100),
        ),
        migrations.RenameField(
            model_name='zabbixhosttemplate',
            old_name='managed',
            new_name='enabled',
        ),
        migrations.AddField(
            model_name='zabbixinterfacetemplate',
            name='object_type',
            field=models.ForeignKey(
                limit_choices_to=HOST_RULE_OBJECT_TYPES,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='+',
                to='contenttypes.contenttype',
            ),
        ),
        migrations.AddField(
            model_name='zabbixinterfacetemplate',
            name='conditions',
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='zabbixinterfacetemplate',
            name='server',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='interface_rules',
                to='netbox_zabbix.zabbixserver',
            ),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),

        # Drop the former match criteria (and the templates/host groups of host templates, which now come from rules)
        *[
            migrations.RemoveField(model_name=model_name, name=field)
            for model_name in ('zabbixhosttemplate', 'zabbixinterfacetemplate')
            for field in CRITERIA_FIELDS
        ],
        migrations.RemoveField(model_name='zabbixhosttemplate', name='templates'),
        migrations.RemoveField(model_name='zabbixhosttemplate', name='groups'),
        migrations.RemoveConstraint(
            model_name='zabbixhosttemplate',
            name='netbox_zabbix_zabbixhosttemplate_proxy_or_proxy_group',
        ),
        migrations.RemoveConstraint(
            model_name='zabbixinterfacetemplate',
            name='netbox_zabbix_zabbixinterfacetemplate_name_unique',
        ),

        # Rename the templates to rules
        migrations.RenameModel(old_name='ZabbixHostTemplate', new_name='ZabbixHostRule'),
        migrations.RenameModel(old_name='ZabbixInterfaceTemplate', new_name='ZabbixInterfaceRule'),
        migrations.RenameField(model_name='zabbixhost', old_name='host_template', new_name='host_rule'),
        migrations.RenameField(
            model_name='zabbixhostinterface', old_name='interface_template', new_name='interface_rule'
        ),
        migrations.AlterModelOptions(
            name='zabbixhostrule',
            options={
                'ordering': ('weight', 'name', 'id'),
                'verbose_name': 'Host Rule',
                'verbose_name_plural': 'Host Rules',
            },
        ),
        migrations.AlterModelOptions(
            name='zabbixinterfacerule',
            options={
                'ordering': ('name', 'id'),
                'verbose_name': 'Interface Rule',
                'verbose_name_plural': 'Interface Rules',
            },
        ),
        migrations.AlterField(
            model_name='zabbixhostrule',
            name='object_type',
            field=models.ForeignKey(
                limit_choices_to=HOST_RULE_OBJECT_TYPES,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='+',
                to='contenttypes.contenttype',
            ),
        ),
        migrations.AlterField(
            model_name='zabbixinterfacerule',
            name='object_type',
            field=models.ForeignKey(
                limit_choices_to=HOST_RULE_OBJECT_TYPES,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='+',
                to='contenttypes.contenttype',
            ),
        ),
        migrations.AlterField(
            model_name='zabbixhostrule',
            name='server',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='host_rules',
                to='netbox_zabbix.zabbixserver',
            ),
        ),
        migrations.AlterField(
            model_name='zabbixhostrule',
            name='proxy',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='host_rules',
                to='netbox_zabbix.zabbixproxy',
            ),
        ),
        migrations.AlterField(
            model_name='zabbixhostrule',
            name='proxy_group',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='host_rules',
                to='netbox_zabbix.zabbixproxygroup',
            ),
        ),
        migrations.AlterField(
            model_name='zabbixhost',
            name='groups',
            field=models.ManyToManyField(blank=True, related_name='hosts', to='netbox_zabbix.zabbixhostgroup'),
        ),
        migrations.AddConstraint(
            model_name='zabbixhostrule',
            constraint=models.UniqueConstraint(fields=('name',), name='netbox_zabbix_zabbixhostrule_name_unique'),
        ),
        migrations.AddConstraint(
            model_name='zabbixhostrule',
            constraint=models.CheckConstraint(
                condition=models.Q(('proxy__isnull', True), ('proxy_group__isnull', True), _connector='OR'),
                name='netbox_zabbix_zabbixhostrule_proxy_or_proxy_group',
                violation_error_message='A host may be monitored by a proxy or a proxy group, but not both',
            ),
        ),
        migrations.AddConstraint(
            model_name='zabbixinterfacerule',
            constraint=models.UniqueConstraint(
                fields=('name',), name='netbox_zabbix_zabbixinterfacerule_name_unique'
            ),
        ),
    ]
