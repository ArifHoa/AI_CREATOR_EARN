from django.conf import settings
from django.utils import translation


class LanguagePreferenceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view_func, view_args, view_kwargs):
        supported_languages = {
            language_code for language_code, _label in settings.LANGUAGES
        }
        if request.user.is_authenticated:
            preferred_language = getattr(
                request.user,
                "preferred_language",
                "",
            )
            if preferred_language in supported_languages:
                override = translation.override(preferred_language)
                override.__enter__()
                request._language_preference_override = override
                request.LANGUAGE_CODE = preferred_language
        return None

    def __call__(self, request):
        response = self.get_response(request)
        override = getattr(request, "_language_preference_override", None)
        if override is not None:
            override.__exit__(None, None, None)
        return response
