import logging
import posixpath

from django.contrib.staticfiles.storage import ManifestStaticFilesStorage

logger = logging.getLogger(__name__)


class BigBlindManifestStaticFilesStorage(ManifestStaticFilesStorage):
    """Hashed static urls (checksum cache busting) that never break rendering.

    Django's ManifestStaticFilesStorage raises ValueError when a name is
    missing from the manifest. This storage falls back instead:

    - a django-cms asset may live in a version suffixed directory
      (divio/django-cms#5860): retry with the version inserted, then strip
      the version segment from the resulting url;
    - anything else (fresh checkout, file referenced by a template but not
      collected, missing manifest during testing) falls back to the plain
      un-hashed static url.

    Compared to the previous version of this class, url() never returns
    None: rendering pages never breaks because of a static file.

    Since Django 5.1 the storage is activated through the STORAGES setting
    (see mysite/common_settings.py), not STATICFILES_STORAGE.

    The source map rewriting patterns are dropped: the vendored minified
    libraries (bootstrap, tom-select) reference their source maps
    (sourceMappingURL=...) but the .map files are not shipped in the
    repository, so they must not be hashed (collectstatic would try to
    hash them on every run and produce a warning per reference).
    """

    patterns = tuple(
        (
            extension,
            # A pattern entry is either a bare regex string or a
            # (regex, template) tuple: filter on the regex only.
            tuple(entry for entry in file_patterns if "sourceMappingURL" not in (entry if isinstance(entry, str) else entry[0])),
        )
        for extension, file_patterns in ManifestStaticFilesStorage.patterns
    )

    def url(self, name, force=True):
        from django.conf import settings

        if settings.DEBUG:
            # Dev (runserver) serves the un-hashed files straight from the
            # app static dirs; the hashed names only exist in STATIC_ROOT,
            # which runserver does not serve -> always 404 in dev.
            return posixpath.join(self.base_url, name)
        pwa_asset_names = (
            "repanier/manifest.webmanifest",
            "repanier/sw.js",
            "repanier/css/preparation.css",
            "repanier/js/preparation-offline.js",
        )
        if name in pwa_asset_names:
            return posixpath.join(self.base_url, name)
        try:
            return super().url(name, force)
        except ValueError:
            # The name may be a django-cms asset referenced without its
            # version directory (divio/django-cms#5860).
            try:
                import cms  # Setting dependent: import lazily
                from cms.utils.urlutils import static_with_version

                return (
                    super()
                    .url(static_with_version(name), force)
                    .replace("/%s/" % cms.__version__, "/")
                )
            except Exception:
                logger.warning('Static file "%s" not found in the manifest.', name)
                return posixpath.join(self.base_url, name)

    def hashed_name(self, name, content=None, filename=None):
        pwa_asset_names = (
            "repanier/manifest.webmanifest",
            "repanier/sw.js",
            "repanier/css/preparation.css",
            "repanier/js/preparation-offline.js",
        )
        if name in pwa_asset_names:
            return name
        try:
            return super().hashed_name(name, content, filename)
        except ValueError:
            # Referenced by a template but not collected: keep the
            # un-hashed name, collectstatic must not fail.
            logger.warning('Static file "%s" could not be hashed.', name)
            return name
