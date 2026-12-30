from django.db import migrations, models
import uuid


class Migration(migrations.Migration):
    dependencies = [
        ('posts', '0004_draft_tag_alter_notification_options_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='PostImage',
            fields=[
                ('id', models.UUIDField(
                    default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                )),
                ('owner_id', models.IntegerField(db_index=True)),
                ('data', models.BinaryField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('posts', models.ManyToManyField(
                    blank=True, related_name='images', to='posts.post'
                )),
            ],
        ),
    ]
