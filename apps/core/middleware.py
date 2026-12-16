from django.http import HttpResponseForbidden
from .models import ModuleConfig


class ModuleToggleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            disabled_prefixes = ModuleConfig.objects.filter(is_enabled=False).values_list("url_prefix", flat=True)
            for prefix in disabled_prefixes:
                if request.path.startswith(prefix):
                    return HttpResponseForbidden("This module is currently turned OFF.")
        return self.get_response(request)