from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('auth_app', '0004_notification')]

    operations = [
        migrations.AddField(
            model_name='notification',
            name='post_id',
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='notification',
            name='source_comment_id',
            field=models.PositiveBigIntegerField(blank=True, null=True, unique=True),
        ),
        migrations.AddIndex(
            model_name='follow',
            index=models.Index(fields=['following_id'], name='follow_following_idx'),
        ),
        migrations.AddIndex(
            model_name='notification',
            index=models.Index(fields=['recipient_id', '-created_at'], name='auth_notice_recipient_idx'),
        ),
        migrations.AddIndex(
            model_name='notification',
            index=models.Index(fields=['recipient_id', 'is_read'], name='auth_notice_read_idx'),
        ),
    ]
