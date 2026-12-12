from django.db import migrations


def revoke_pending_owner_invitations(apps, schema_editor):
    OrganizationInvitation = apps.get_model("organizations", "OrganizationInvitation")
    OrganizationInvitation.objects.using(schema_editor.connection.alias).filter(
        role="owner",
        status="pending",
    ).update(status="revoked")


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0004_hash_invitation_tokens"),
    ]

    operations = [
        migrations.RunPython(
            revoke_pending_owner_invitations,
            migrations.RunPython.noop,
        ),
    ]
