from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('auth_app', '0007_email_otp')]

    operations = [
        migrations.CreateModel(
            name='OAuthIdentity',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('provider', models.CharField(max_length=12)),
                ('subject', models.CharField(max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='oauth_identities', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'constraints': [
                    models.UniqueConstraint(fields=('provider', 'subject'), name='oauth_unique_subject'),
                    models.UniqueConstraint(fields=('user', 'provider'), name='oauth_one_per_provider'),
                ],
            },
        ),
        migrations.CreateModel(
            name='OAuthAttempt',
            fields=[
                ('browser_digest', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('state_digest', models.CharField(max_length=64, unique=True)),
                ('provider', models.CharField(max_length=12)),
                ('stage', models.CharField(default='started', max_length=12)),
                ('verifier', models.CharField(max_length=128)),
                ('nonce', models.CharField(max_length=128)),
                ('subject', models.CharField(blank=True, default='', max_length=255)),
                ('email', models.EmailField(blank=True, default='', max_length=254)),
                ('expires_at', models.DateTimeField(db_index=True)),
                ('link_user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
