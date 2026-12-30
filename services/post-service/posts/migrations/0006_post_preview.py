from django.db import migrations, models

from posts.previews import article_preview


def populate_previews(apps, schema_editor):
    Post = apps.get_model('posts', 'Post')
    # Batch existing articles, preserving their content and timestamps.
    db = schema_editor.connection.alias
    batch = []
    for post in Post.objects.using(db).only('id', 'content').order_by('id').iterator(chunk_size=100):
        post.excerpt, post.preview_image_id = article_preview(post.content)
        batch.append(post)
        if len(batch) == 100:
            Post.objects.using(db).bulk_update(batch, ['excerpt', 'preview_image_id'])
            batch.clear()
    if batch:
        Post.objects.using(db).bulk_update(batch, ['excerpt', 'preview_image_id'])


class Migration(migrations.Migration):
    dependencies = [('posts', '0005_postimage')]
    operations = [
        migrations.AddField(
            model_name='post', name='excerpt',
            field=models.CharField(max_length=181, blank=True, default=''),
        ),
        migrations.AddField(
            model_name='post', name='preview_image_id',
            field=models.UUIDField(null=True, blank=True, editable=False),
        ),
        migrations.RunPython(populate_previews, migrations.RunPython.noop),
    ]
