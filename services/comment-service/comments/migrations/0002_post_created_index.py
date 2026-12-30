from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('comments', '0001_initial')]

    operations = [
        migrations.AddIndex(
            model_name='comment',
            index=models.Index(fields=['post_id', '-created_at'], name='comment_post_created_idx'),
        ),
    ]
