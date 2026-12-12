from django import forms
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from .models import Organization, OrganizationMember


class OrganizationForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ("name", "logo")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError(_("Organization name is required."))
        slug = slugify(name, allow_unicode=True)
        if not slug:
            raise forms.ValidationError(_("Enter an organization name that can form a URL."))
        organizations = Organization.objects.filter(slug=slug)
        if self.instance.pk:
            organizations = organizations.exclude(pk=self.instance.pk)
        if organizations.exists():
            raise forms.ValidationError(_("An organization with a similar name already exists."))
        return name

    def save(self, commit=True):
        organization = super().save(commit=False)
        organization.slug = slugify(organization.name, allow_unicode=True)
        if commit:
            organization.save()
        return organization


class OrganizationInvitationForm(forms.Form):
    email = forms.EmailField(label=_("Email address"))
    role = forms.ChoiceField(
        label=_("Role"),
        choices=tuple(
            choice
            for choice in OrganizationMember.Role.choices
            if choice[0] != OrganizationMember.Role.OWNER
        ),
        initial=OrganizationMember.Role.VIEWER,
    )
