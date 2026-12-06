from django.db import migrations, models
import django.db.models.deletion


def register_missing_floors(apps, schema_editor):
    Room = apps.get_model('rooms', 'Room')
    Floor = apps.get_model('rooms', 'Floor')
    alias = schema_editor.connection.alias
    numbers = set(Room.objects.using(alias).order_by().values_list('floor', flat=True))
    # Preserve Room's default floor, including on a fresh installation.
    numbers.add(1)
    existing = set(Floor.objects.using(alias).values_list('number', flat=True))
    Floor.objects.using(alias).bulk_create(
        [Floor(number=number) for number in sorted(numbers - existing)],
    )


class Migration(migrations.Migration):
    dependencies = [('rooms', '0030_whole_kwh_billing')]

    operations = [
        migrations.RunPython(register_missing_floors, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='room',
            name='floor',
            field=models.ForeignKey(
                to='rooms.floor', db_column='floor',
                on_delete=django.db.models.deletion.PROTECT,
                related_name='rooms', default=1, verbose_name='Tầng',
            ),
        ),
    ]
