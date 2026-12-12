import hashlib

from django.db import migrations


def hash_existing_invitation_tokens(apps, schema_editor):
    OrganizationInvitation = apps.get_model("organizations", "OrganizationInvitation")
    database = schema_editor.connection.alias
    for invitation in OrganizationInvitation.objects.using(database).only("pk", "token").iterator():
        digest = hashlib.sha256(invitation.token.encode("utf-8")).hexdigest()
        OrganizationInvitation.objects.using(database).filter(pk=invitation.pk).update(
            token=digest
        )


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0003_dataretentionpolicy"),
    ]

    operations = [
        migrations.RunPython(
            hash_existing_invitation_tokens,
            migrations.RunPython.noop,
        ),
    ]
