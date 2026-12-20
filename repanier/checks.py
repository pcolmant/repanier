"""System checks for the extension boundary (repanier.extensions).

Registered at boot (imported from ``RepanierConfig.ready``): every entry
of ``DJANGO_SETTINGS_INSTALLED_EXTENSIONS`` must be an importable app
config exposing a callable ``repanier_ready`` - otherwise the extension
would be silently inactive on the site.
"""
import importlib

from django.conf import settings
from django.core.checks import Error, register


@register()
def check_installed_extensions(app_configs=None, **kwargs):
    errors = []
    entries = getattr(settings, "DJANGO_SETTINGS_INSTALLED_EXTENSIONS", ())
    for entry in entries:
        try:
            module_path, _, class_name = entry.rpartition(".")
            if not module_path:
                raise ImportError("not a qualified path")
            config_class = getattr(importlib.import_module(module_path), class_name)
        except (ImportError, AttributeError, ValueError):
            errors.append(
                Error(
                    "DJANGO_SETTINGS_INSTALLED_EXTENSIONS: the entry %r is not "
                    "an importable app config path (module %r, class %r)."
                    % (entry, entry.rpartition(".")[0], entry.rpartition(".")[2]),
                    hint="Fix the .ini of the site or install the extension "
                    "package; use the fully qualified path, e.g. "
                    "'my_extension.apps.MyExtensionConfig'.",
                    id="repanier.E001",
                )
            )
            continue
        if not callable(getattr(config_class, "repanier_ready", None)):
            errors.append(
                Error(
                    "The extension %r is listed in "
                    "DJANGO_SETTINGS_INSTALLED_EXTENSIONS but its AppConfig "
                    "exposes no callable 'repanier_ready': it would never be "
                    "discovered by repanier.extensions." % entry,
                    hint="Add a repanier_ready() method to the AppConfig, or "
                    "remove the entry from the .ini of the site.",
                    id="repanier.E002",
                )
            )
    return errors
