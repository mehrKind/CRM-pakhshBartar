import uuid
from django.db import migrations, models

def populate(apps,schema_editor):
    Purchase=apps.get_model('purchases','Purchase')
    for pk in Purchase.objects.using(schema_editor.connection.alias).values_list('pk',flat=True).iterator():
        Purchase.objects.using(schema_editor.connection.alias).filter(pk=pk).update(client_reference=uuid.uuid4())

class Migration(migrations.Migration):
    dependencies=[('purchases','0001_initial')]
    operations=[
        migrations.AddField(model_name='purchase',name='client_reference',field=models.UUIDField(null=True,editable=False)),
        migrations.RunPython(populate,migrations.RunPython.noop),
        migrations.AlterField(model_name='purchase',name='client_reference',field=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)),
    ]
