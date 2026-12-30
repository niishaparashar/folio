from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('auth_app', '0006_avatar')]

    operations = [
        migrations.CreateModel(
            name='EmailOTPChallenge',
            fields=[
                ('id', models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ('purpose', models.CharField(max_length=12)),
                ('email_digest', models.CharField(max_length=64)),
                ('code_digest', models.CharField(editable=False, max_length=64)),
                ('eligible', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('expires_at', models.DateTimeField(db_index=True)),
                ('attempts_remaining', models.PositiveSmallIntegerField(default=5)),
                ('consumed_at', models.DateTimeField(blank=True, null=True)),
                ('user', models.ForeignKey(
                    blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={'indexes': [models.Index(fields=['purpose', 'email_digest'], name='otp_email_purpose_idx')]},
        ),
        migrations.CreateModel(
            name='EmailOTPRate',
            fields=[
                ('key', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('started_at', models.DateTimeField(db_index=True)),
                ('count', models.PositiveIntegerField(default=0)),
                ('last_at', models.DateTimeField(blank=True, null=True)),
            ],
        ),
    ]
