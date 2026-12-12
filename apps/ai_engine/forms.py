from django import forms

from .models import AIProviderConfig


class AIProviderConfigForm(forms.ModelForm):
    class Meta:
        model = AIProviderConfig
        fields = (
            "name",
            "provider",
            "model",
            "endpoint",
            "api_key_reference",
            "authorization_confirmed",
            "data_processing_disclosure",
            "is_active",
        )
        widgets = {
            "data_processing_disclosure": forms.Textarea(attrs={"rows": 4}),
        }
