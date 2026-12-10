import configparser
import datetime
import os

from django.utils.translation import get_language_info

from .settings import *

EMPTY_STRING = ""
REPANIER_SETTINGS_VERSION = "repanier"
# LOGGING is ignored in Django settings.py :
# https://stackoverflow.com/questions/53014435/why-is-logging-in-my-django-settings-py-ignored


from django.utils.translation import gettext_lazy


def gettext(s):
    # The translation machinery cannot run while the settings module is
    # still being imported: return a lazy proxy, evaluated at display time
    # with the language of the current user. This translates the django
    # CMS template names, placeholder names and help menu entries
    # configured below - provided the mysite locale catalog (compiled
    # django.mo in mysite/locale) is up to date.
    return gettext_lazy(s)


# def get_allowed_mail_extension(site_name):
#     try:
#         component = site_name.split(".")
#         if component[-1] == "local":
#             allowed_mail_extension = "@repanier.be"
#         else:
#             allowed_mail_extension = "@{}.{}".format(component[-2], component[-1])
#     except:
#         allowed_mail_extension = "@repanier.be"
#     return allowed_mail_extension


def get_group_name(site_name):
    try:
        return (site_name.split(".")[0]).capitalize()
    except:
        return "Repanier"


# os.path.realpath resolves symlinks and os.path.abspath doesn't.
PROJECT_DIR = Path(__file__).parent
REPANIER_DIR = PROJECT_DIR.parent / REPANIER_SETTINGS_VERSION
PROJECT_PATH = Path(".")
DJANGO_SETTINGS_SITE_NAME = PROJECT_DIR.name
# PROJECT_DIR = os.path.abspath(os.path.dirname(__file__))
# PROJECT_PATH, DJANGO_SETTINGS_SITE_NAME = os.path.split(PROJECT_DIR)
os.sys.path.insert(0, PROJECT_PATH)
# print("---- common_settings.py - Python path is : ", os.sys.path)

conf_file_name = PROJECT_DIR / (DJANGO_SETTINGS_SITE_NAME + ".ini")
if not conf_file_name.exists():
    print(
        "---- common_settings.py - /!\\ settings file <{}> not found".format(
            conf_file_name
        )
    )
    raise SystemExit(-1)
config = configparser.ConfigParser()
config.read(conf_file_name, encoding="utf-8")

ADMIN_EMAIL = config.get("DJANGO_SETTINGS", "DJANGO_SETTINGS_ADMIN_EMAIL")
ADMIN_NAME = config.get("DJANGO_SETTINGS", "DJANGO_SETTINGS_ADMIN_NAME")
DJANGO_SETTINGS_CACHE = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_CACHE", fallback="/var/tmp/django-cache"
)
DJANGO_SETTINGS_DATABASE_ENGINE = config.get(
    "DJANGO_SETTINGS",
    "DJANGO_SETTINGS_DATABASE_ENGINE",
    fallback="django.db.backends.postgresql",
)
DJANGO_SETTINGS_DATABASE_HOST = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DATABASE_HOST", fallback="127.0.0.1"
)
DJANGO_SETTINGS_DATABASE_NAME = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DATABASE_NAME"
)
DJANGO_SETTINGS_DATABASE_PASSWORD = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DATABASE_PASSWORD"
)
DJANGO_SETTINGS_DATABASE_PORT = config.getint(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DATABASE_PORT", fallback=5432
)
DJANGO_SETTINGS_DATABASE_USER = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DATABASE_USER"
)
DEBUG = config.getboolean("DJANGO_SETTINGS", "DJANGO_SETTINGS_DEBUG", fallback=False)
# NO debug tool if not in debug mode
DJANGO_SETTINGS_DEBUG_TOOLBAR = DEBUG and config.getboolean(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_DEBUG_TOOLBAR", fallback=False
)
EMAIL_HOST = config.get("DJANGO_SETTINGS", "DJANGO_SETTINGS_EMAIL_HOST")
EMAIL_HOST_PASSWORD = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_EMAIL_HOST_PASSWORD"
)
SERVER_EMAIL = EMAIL_HOST_USER = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_EMAIL_HOST_USER"
)
EMAIL_PORT = config.getint(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_EMAIL_PORT", fallback=587
)
EMAIL_USE_TLS = config.getboolean(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_EMAIL_USE_TLS", fallback=True
)
DJANGO_SETTINGS_LANGUAGE = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_LANGUAGE", fallback="fr"
)
DJANGO_SETTINGS_LOGGING = config.getboolean(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_LOGGING", fallback=False
)
DJANGO_SETTINGS_SESSION = config.get(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_SESSION", fallback="/var/tmp/django-session"
)

REPANIER_SETTINGS_COORDINATOR_EMAIL = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_COORDINATOR_EMAIL", fallback=ADMIN_EMAIL
)
REPANIER_SETTINGS_COORDINATOR_NAME = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_COORDINATOR_NAME", fallback=ADMIN_NAME
)
REPANIER_SETTINGS_COORDINATOR_PHONE = config.get(
    "REPANIER_SETTINGS",
    "REPANIER_SETTINGS_COORDINATOR_PHONE",
    fallback="+32 475 73 11 35",
)
REPANIER_SETTINGS_COUNTRY = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_COUNTRY", fallback="be"
)
REPANIER_SETTINGS_BCC_ALL_EMAIL_TO = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_BCC_ALL_EMAIL_TO", fallback=EMPTY_STRING
)
# The signing key of the Repanier passport: the same value in the ini
# of every site of the repanier.be family lets a sign in on one site
# open the member sessions on the others. Empty falls back on the
# SECRET_KEY: the site keeps working, the passport stays local.
REPANIER_SETTINGS_PASSPORT_SIGNING_KEY = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_PASSPORT_SIGNING_KEY", fallback=EMPTY_STRING
)
REPANIER_SETTINGS_BREVO_WEBHOOK_TOKEN = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_BREVO_WEBHOOK_TOKEN", fallback=EMPTY_STRING
)

# The confirmation step is on as soon as the site sets a grace period
# for the unconfirmed-order reservation: no grace, no confirmation.
REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER = config.has_option(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_ORDER_CONFIRMATION_GRACE"
)
# The grace of the unconfirmed-order reservation, in minutes. Default:
# one hour. A test site may shorten it (e.g. 12) not to wait an hour
# while exercising the countdown and its popups.
REPANIER_ORDER_CONFIRMATION_GRACE = datetime.timedelta(
    minutes=config.getint(
        "REPANIER_SETTINGS",
        "REPANIER_SETTINGS_ORDER_CONFIRMATION_GRACE",
        fallback=60,
    )
)
REPANIER_SETTINGS_REPLY_ALL_EMAIL_TO = config.get(
    "REPANIER_SETTINGS",
    "REPANIER_SETTINGS_REPLY_ALL_EMAIL_TO",
    fallback=EMAIL_HOST_USER,
)
REPANIER_SETTINGS_ROUND_INVOICES = config.getboolean(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_ROUND_INVOICES", fallback=False
)
REPANIER_SETTINGS_SMS_GATEWAY_MAIL = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_SMS_GATEWAY_MAIL", fallback=EMPTY_STRING
)
REPANIER_SETTINGS_BOOTSTRAP_CSS = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_BOOTSTRAP_CSS", fallback="bootstrap.css"
)
REPANIER_SETTINGS_SEND_AN_EMAIL_ON_START_UP = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_SEND_AN_EMAIL_ON_START_UP", fallback=False
)
REPANIER_SETTINGS_REPANIER_POLL_ENABLED = config.get(
    "REPANIER_SETTINGS", "REPANIER_SETTINGS_REPANIER_POLL_ENABLED", fallback=False
)


ALLOWED_HOSTS = []
for name in config.options("ALLOWED_HOSTS"):
    allowed_host = config.get("ALLOWED_HOSTS", name)
    ALLOWED_HOSTS.append(allowed_host)

# print("---- common_settings.py - Allowed hosts: {}".format(ALLOWED_HOSTS))
# REPANIER_SETTINGS_ALLOWED_MAIL_EXTENSION = get_allowed_mail_extension(DJANGO_SETTINGS_ALLOWED_HOSTS[0])
REPANIER_SETTINGS_GROUP_NAME = config.get(
    "REPANIER_SETTINGS",
    "REPANIER_SETTINGS_GROUP_NAME",
    fallback=get_group_name(ALLOWED_HOSTS[0]),
)
# DEFAULT_FROM_EMAIL = "{} <{}>".format(REPANIER_SETTINGS_GROUP_NAME, EMAIL_HOST_USER)
# DEFAULT_FROM_EMAIL = "{} <nrply@repanier.be>".format(REPANIER_SETTINGS_GROUP_NAME)
DEFAULT_FROM_EMAIL = "{} <{}>".format(
    REPANIER_SETTINGS_GROUP_NAME, REPANIER_SETTINGS_REPLY_ALL_EMAIL_TO
)

SILENCED_SYSTEM_CHECKS = [
    "treebeard.E001",
]

DJANGO_SETTINGS_DATES_SEPARATOR = ","
DJANGO_SETTINGS_DAY_MONTH = "%d-%m"
DJANGO_SETTINGS_DATE = "%d-%m-%Y"
DJANGO_SETTINGS_DATETIME = "%d-%m-%Y %H:%M"

# Since Django 5.1 STATICFILES_STORAGE has been removed in favor of the
# STORAGES dict below. The staticfiles storage produces checksummed
# urls (cache busting) through the repanier backend, tolerant to names
# missing from the manifest (fresh checkout, tests without collectstatic).
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "repanier.big_blind_static.BigBlindManifestStaticFilesStorage",
    },
}

# Directory where working files, such as media and databases are kept
MEDIA_DIR = PROJECT_DIR / "media"
# print("---- common_settings.py - media dir : {}".format(MEDIA_DIR))
MEDIA_PUBLIC_DIR = MEDIA_DIR / "public"
# print("---- common_settings.py - media public dir : {}".format(MEDIA_PUBLIC_DIR))
MEDIA_ROOT = MEDIA_PUBLIC_DIR
MEDIA_URL = "/media/"

STATIC_DIR = PROJECT_DIR / "collect-static"
# print("---- common_settings.py - static dir : {}".format(STATIC_DIR))
STATIC_ROOT = STATIC_DIR
STATIC_URL = "/static/"


def get_repanier_css_name(template_name):
    return os.path.join(
        REPANIER_SETTINGS_VERSION, template_name
    )



CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"
if REPANIER_SETTINGS_BOOTSTRAP_CSS == "pulse-nunito":
    # https://fonts.google.com/specimen/Nunito
    REPANIER_SETTINGS_BOOTSTRAP_FONT_PATH = get_repanier_css_name(
        os.path.join("bootstrap", "fonts", "nunito.css")
    )
    # https://bootswatch.com/pulse/
    # https://bootstrap.build/app/project/iIFADbwMUkHo
    REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH = get_repanier_css_name(
        os.path.join("bootstrap", "css", "bootstrap.pulse.min.css")
    )
elif REPANIER_SETTINGS_BOOTSTRAP_CSS == "pulse-comfortaa":
    # https://fonts.google.com/specimen/Nunito
    REPANIER_SETTINGS_BOOTSTRAP_FONT_PATH = get_repanier_css_name(
        os.path.join("bootstrap", "fonts", "comfortaa.css")
    )
    # https://bootswatch.com/pulse/
    # https://bootstrap.build/app/project/iIFADbwMUkHo
    REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH = get_repanier_css_name(
        os.path.join("bootstrap", "css", "bootstrap.pulse.min.css")
    )
else:
    REPANIER_SETTINGS_BOOTSTRAP_FONT_PATH = EMPTY_STRING
    # https://getbootstrap.com/docs/versions/
    REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH = get_repanier_css_name(
        os.path.join("bootstrap", "css", REPANIER_SETTINGS_BOOTSTRAP_CSS)
    )
# https://github.com/twbs/icons/releases/download/v1.11.3/bootstrap-icons-1.11.3.zip
# Move the fonts woff and woff2 to bootstrap/icons/fonts and update the path in bootstrap-icons.min.css
REPANIER_SETTINGS_BOOTSTRAP_ICON_PATH = get_repanier_css_name(
    os.path.join("bootstrap", "icons", "bootstrap-icons.min.css")
)
REPANIER_SETTINGS_CUSTOM_CSS_PATH = get_repanier_css_name(
    os.path.join("css", "custom.css")
)
REPANIER_SETTINGS_BOOTSTRAP_JS_PATH = get_repanier_css_name(
    os.path.join("bootstrap", "js", "bootstrap.bundle.min.js")
)
REPANIER_SETTINGS_HTMX_PATH = get_repanier_css_name(
    os.path.join("htmx", "js", "htmx.min.js")
)

if DEBUG:
    print("---- common_settings.py - settings file is : <{}>".format(conf_file_name))
    print(
        "---- common_settings.py - bootstrap css path : {}".format(
            REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH
        )
    )


###################### LUT_CONFIRM
if REPANIER_SETTINGS_CUSTOMER_MUST_CONFIRM_ORDER:
    LOCK_UNICODE = "📧"  # "🔑"  # "✓"  # "✉" "📧" "🔏"
else:
    LOCK_UNICODE = EMPTY_STRING

LUT_CONFIRM = ((True, LOCK_UNICODE), (False, EMPTY_STRING))

###################### DEBUG
DEBUG_PROPAGATE_EXCEPTIONS = DEBUG

ADMINS = ((ADMIN_NAME, ADMIN_EMAIL),)
######################

DATABASES = {
    "default": {
        "ENGINE": DJANGO_SETTINGS_DATABASE_ENGINE,
        "NAME": DJANGO_SETTINGS_DATABASE_NAME,  # Or path to database file if using sqlite3.
        "USER": DJANGO_SETTINGS_DATABASE_USER,
        "PASSWORD": DJANGO_SETTINGS_DATABASE_PASSWORD,
        "HOST": DJANGO_SETTINGS_DATABASE_HOST,
        "PORT": DJANGO_SETTINGS_DATABASE_PORT,  # Set to empty string for default.
        # The test database must match the encoding of the real
        # database: JSON values may contain non-ASCII characters, and
        # PostgreSQL refuses Unicode escapes when the server encoding
        # is SQL_ASCII (the template1 default).
        "TEST": {"CHARSET": "UTF8", "TEMPLATE": "template0"},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
# DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

###################### I18N

TIME_ZONE = "Europe/Brussels"
USE_TZ = True
USE_L10N = True
USE_THOUSAND_SEPARATOR = True
THOUSAND_SEPARATOR = "."
NUMBER_GROUPING = 3
DECIMAL_SEPARATOR = ","

SITE_ID = 1
ROOT_URLCONF = "{}.urls".format(DJANGO_SETTINGS_SITE_NAME)
WSGI_APPLICATION = "{}.wsgi.application".format(DJANGO_SETTINGS_SITE_NAME)

USE_X_FORWARDED_HOST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
SESSION_COOKIE_HTTPONLY = True
SESSION_FILE_PATH = DJANGO_SETTINGS_SESSION
# HTTPS enforcement. Prod keeps the secure defaults (fallback=True); a dev
# ini can set DJANGO_SETTINGS_SECURE_SSL_REDIRECT=False to click through the
# site over plain http with runserver (cookies Secure are disabled too,
# otherwise the browser would not send them over http).
SECURE_SSL_REDIRECT = config.getboolean(
    "DJANGO_SETTINGS", "DJANGO_SETTINGS_SECURE_SSL_REDIRECT", fallback=True
)
SESSION_COOKIE_SECURE = SECURE_SSL_REDIRECT
CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT
SECURE_HSTS_SECONDS = 1  # 3600 = 1 hour; 31536000 1 year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_REFERRER_POLICY = "same-origin"


##################### Application definition : Django & Django CMS
LOCALE_PATHS = (PROJECT_DIR / "locale", REPANIER_DIR / "locale")

INSTALLED_APPS = (
    "dal",  # django-autocomplete-light for template precedence
    "dal_select2",  # django-autocomplete-light for template precedence
    "{}.apps.RepanierConfig".format(
        REPANIER_SETTINGS_VERSION
    ),  # ! Important : First installed app for template precedence
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.sitemaps",
    "django.contrib.staticfiles",
    "django.contrib.messages",
    "django.contrib.postgres",
    # "djangocms_text",
    # "djangocms_text.contrib.text_ckeditor4",
    "djangocms_text_ckeditor",  # note this needs to be above the 'cms' entry, required to run django CMS
    "admin_auto_filters",  # django-admin-autocomplete-filter
    "djangocms_link",
    "djangocms_file",
    "djangocms_picture",
    "djangocms_video",
    # "djangocms_googlemap",
    # "djangocms_snippet",
    # "djangocms_style",
    # DO NOT USE IT "djangocms_versioning", # required to run django CMS
    "djangocms_alias",  # required to run django CMS
    # "django_extensions", # Need only to be present on dev environment
    "cms",  # required to run django CMS
    "menus",  # required to run django CMS
    "treebeard",  # required to run django CMS
    "filer",  # required to run django CMS
    "easy_thumbnails",  # required to run django CMS
    "easy_thumbnails.optimize",
    # "djangocms_frontend",
    # "djangocms_frontend.contrib.accordion",
    # "djangocms_frontend.contrib.alert",
    # "djangocms_frontend.contrib.badge",
    # "djangocms_frontend.contrib.card",
    # "djangocms_frontend.contrib.carousel",
    # "djangocms_frontend.contrib.collapse",
    # "djangocms_frontend.contrib.content",
    # "djangocms_frontend.contrib.grid",
    # "djangocms_frontend.contrib.image",
    # "djangocms_frontend.contrib.jumbotron",
    # "djangocms_frontend.contrib.link",
    # "djangocms_frontend.contrib.listgroup",
    # "djangocms_frontend.contrib.media",
    # "djangocms_frontend.contrib.tabs",
    # "djangocms_frontend.contrib.utilities",
    "sekizai",  # required to run django CMS
    "mptt",
    "django_mptt_admin",
    "reversion",
    "parler",
    "import_export",
    "rest_framework",
    "easy_select2",
    "recurrence",
    "crispy_forms",
    "crispy_bootstrap3",  # activated or not below, see : TEMPLATE_PACK
    "crispy_bootstrap5",  # activated or not below, see : TEMPLATE_PACK
    "django.forms",  # must be last! because of the FORM_RENDERER setting below.
    # For the templates we don’t override, we still want the renderer to look in Django’s form app
    # "djangocms_4_migration"
)

# set djangocms and filer plugins as cmsplugin for ckeditor
# and such remove access to cmsplugin_filer and cmsplugin_cascade plugins from ckeditor cmsplugin
text_only_plugins = [
    "LinkPlugin",  # djangocms_link
    "PicturePlugin",  # djangocms_picture
    "FilePlugin",  # filer
    "FolderPlugin",  # filer
    "VideoPlayerPlugin",  # djangocms_video
]

MIGRATION_MODULES = {
    REPANIER_SETTINGS_VERSION: "{}.migrations.{}".format(
        REPANIER_SETTINGS_VERSION, DJANGO_SETTINGS_SITE_NAME
    )
}

# http://docs.django-cms.org/en/develop/how_to/caching.html

MIDDLEWARE = (
    "django.middleware.cache.UpdateCacheMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "cms.middleware.utils.ApphookReloadMiddleware",  # not required but useful to run django CMS
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # required to run django CMS
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "{}.middleware.repanier_passport_middleware".format(REPANIER_SETTINGS_VERSION),
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "cms.middleware.user.CurrentUserMiddleware",  # required to run django CMS
    "cms.middleware.page.CurrentPageMiddleware",  # required to run django CMS
    "cms.middleware.toolbar.ToolbarMiddleware",  # required to run django CMS
    "cms.middleware.language.LanguageCookieMiddleware",  # required to run django CMS
    "{}.middleware.admin_filter_middleware".format(REPANIER_SETTINGS_VERSION),
    "django.middleware.cache.FetchFromCacheMiddleware",
)

if DJANGO_SETTINGS_DEBUG_TOOLBAR:
    INSTALLED_APPS += ("debug_toolbar",)
    INTERNAL_IPS = ["10.0.2.2"]
    MIDDLEWARE = ("debug_toolbar.middleware.DebugToolbarMiddleware",) + MIDDLEWARE

CONTEXT_PROCESSORS = [
    "django.template.context_processors.debug",
    "django.template.context_processors.request",
    "django.template.context_processors.i18n",  # required to run django CMS
    "django.template.context_processors.media",
    "django.template.context_processors.static",
    "django.template.context_processors.tz",
    "django.template.context_processors.csrf",
    "django.contrib.auth.context_processors.auth",
    "django.contrib.messages.context_processors.messages",
    "sekizai.context_processors.sekizai",
    "cms.context_processors.cms_settings",  # required to run django CMS
    "{}.context_processors.repanier_settings".format(REPANIER_SETTINGS_VERSION),
]

# Django 3.0
X_FRAME_OPTIONS = "SAMEORIGIN"  # required to run django CMS

# https://www.caktusgroup.com/blog/2018/06/18/make-all-your-django-forms-better/
# The default form renderer is the DjangoTemplates renderer uses its own template engine,
# separate from the project settings.
# It will load the default widgets first and then look in the project settings for widget templates
# for all custom widgets.
#
# The TemplateSettings renderer, instead, loads templates exactly as the rest of the project.

FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

if DEBUG:
    TEMPLATES = [
        {
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "DIRS": [
                os.path.join(
                    PROJECT_PATH,
                    REPANIER_SETTINGS_VERSION,
                    "templates",  # required to run django CMS
                )
            ],
            # "APP_DIRS": True,
            "OPTIONS": {
                "context_processors": CONTEXT_PROCESSORS,
                "loaders": [
                    "django.template.loaders.filesystem.Loader",
                    "django.template.loaders.app_directories.Loader",
                ],
                "debug": True,
            },
        }
    ]
else:
    TEMPLATES = [
        {
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "DIRS": [
                os.path.join(
                    PROJECT_PATH,
                    REPANIER_SETTINGS_VERSION,
                    "templates",
                )
            ],
            # 'APP_DIRS': True,
            "OPTIONS": {
                "context_processors": CONTEXT_PROCESSORS,
                "loaders": [
                    (
                        "django.template.loaders.cached.Loader",
                        [
                            "django.template.loaders.filesystem.Loader",
                            "django.template.loaders.app_directories.Loader",
                        ],
                    )
                ],
                "debug": False,
            },
        }
    ]


CMS_PERMISSION = False
CMS_PUBLIC_FOR = "all"
CMS_SHOW_START_DATE = False
CMS_SHOW_END_DATE = False
CMS_SEO_FIELDS = False
CMS_URL_OVERWRITE = True
CMS_MENU_TITLE_OVERWRITE = True
CMS_REDIRECTS = True
CMS_ENABLE_HELP = False
CMS_EXTRA_HELP_MENU_ITEMS = (
    ("Guide administrateur (FR)", "/repanier/admin-guide/fr/"),
    ("Beheerdersgids (NL)", "/repanier/admin-guide/nl/"),
    ("Administratorhandbuch (DE)", "/repanier/admin-guide/de/"),
    ("Administrator guide (EN)", "/repanier/admin-guide/en/"),
    ("Guía de administrador (ES)", "/repanier/admin-guide/es/"),
    ("Guida amministratore (IT)", "/repanier/admin-guide/it/"),
    (
        gettext("django CMS guide"),
        "https://docs.google.com/document/d/1f5eWyD_sxUSok436fSqDI0NHcpQ88CXQoDoQm9ZXb0s/",
    ),
)
CMS_CONFIRM_VERSION4 = True

DJANGOCMS_PICTURE_RESPONSIVE_IMAGES = True

# DJANGOCMS_TEXT_EDITOR = "djangocms_text.contrib.text_ckeditor4.ckeditor4"

CKEDITOR_SETTINGS = {
    "language": "{{ language }}",
    "toolbar_CMS": [
        [
            "Undo",
            "Redo",
            "cmsplugins",
            "ShowBlocks",
            "Format",
            "TextColor",
            "BGColor",
            "Smiley",
            "PasteText",
            "Maximize",
            "Bold",
            "Italic",
            "Underline",
            "Subscript",
            "Superscript",
            "RemoveFormat",
            "JustifyLeft",
            "JustifyCenter",
            "JustifyRight",
            "HorizontalRule",
            "NumberedList",
            "BulletedList",
            "Outdent",
            "Indent",
            "Table",
            "Source",
        ]
    ],
    "toolbar_HTMLField": [
        "Format",
        "Bold",
        "Italic",
        "TextColor",
        "Smiley",
        "-",
        "NumberedList",
        "BulletedList",
        "RemoveFormat",
        "Preview",
        "Cut",
        "Copy",
        "PasteText",
        "Link",
        "-",
        "Undo",
        "Redo",
        "Source",
    ],
    "forcePasteAsPlainText": "true",
    "format_tags": "p;h2;h3;h4;h5",
    # format_test = { element : 'span', attributes : { 'class' : 'test' }, styles: { color: 'blue'}, 'name': 'Test Name' };
    "contentsCss": "{}{}".format(STATIC_URL, REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH),
    # NOTE: Some versions of CKEditor will pre-sanitize your text before
    # passing it to the web server, rendering the above settings useless.
    # To ensure this does not happen, you may need to add
    # the following parameters to CKEDITOR_SETTINGS:
    "basicEntities": False,
    "entities": False,
    "enterMode": 2,
    # Do not dispaly the HTML Path below the edit window
    "removePlugins": "elementspath",
    # 'stylesSet' : 'my_styles:{}js/ckeditor-styles.js'.format(STATIC_URL),
    # 'stylesSet': format_lazy('default:{}', reverse_lazy('admin:cascade_texticon_wysiwig_config')),
}

CKEDITOR_SETTINGS_MODEL2 = {
    "language": "{{ language }}",
    "toolbar_HTMLField": [
        [
            "Bold",
            "Italic",
            "TextColor",
            "Smiley",
            "-",
            "NumberedList",
            "BulletedList",
            "RemoveFormat",
        ],
        [
            "Preview",
            "Cut",
            "Copy",
            "PasteText",
            "Simplebox",
            "Link",
            "-",
            "Undo",
            "Redo",
        ],
        ["Source"],
    ],
    # 'extraPlugins': 'simplebox',
    "forcePasteAsPlainText": "true",
    # 'skin': 'moono',
    "contentsCss": "{}{}".format(STATIC_URL, REPANIER_SETTINGS_BOOTSTRAP_CSS_PATH),
    "removeFormatTags": "iframe,big,code,del,dfn,em,font,ins,kbd,q,s,samp,small,strike,strong,sub,sup,tt,u,var",
    "basicEntities": False,
    "entities": False,
    "enterMode": 2,
    "removePlugins": "elementspath",
}

# Drag & Drop Images
# TEXT_SAVE_IMAGE_FUNCTION = 'djangocms_text_ckeditor.picture_save.create_picture_plugin'

# djangocms-text-ckeditor uses html5lib to sanitize HTML
# to avoid security issues and to check for correct HTML code.
# Sanitisation may strip tags usesful for some use cases such as iframe;
# you may customize the tags and attributes allowed by overriding
# the TEXT_ADDITIONAL_TAGS and TEXT_ADDITIONAL_ATTRIBUTES settings:
# djangocms_text_ckeditor
TEXT_ADDITIONAL_ATTRIBUTES = ("class", "scrolling", "allowfullscreen", "frameborder")
TEXT_ADDITIONAL_TAGS = ("span", "iframe")
# djangocms_text
# settings.TEXT_ADDITIONAL_ATTRIBUTES: (text.W002) The TEXT_ADDITIONAL_ATTRIBUTES setting has changed.
# Please use the TEXT_ADDITIONAL_ATTRIBUTES setting with a dictionary instead. Have an entry for each tag and specify allowed attributes for the tag as a set.
#         HINT: TEXT_ADDITIONAL_ATTRIBUTES = {"*": {'allowfullscreen', 'class', 'frameborder', 'scrolling'}}
# settings.TEXT_ADDITIONAL_TAGS: (text.W001) The TEXT_ADDITIONAL_TAGS setting is deprecated and will be removed in a future release.
# Please use the TEXT_ADDITIONAL_ATTRIBUTES setting with a dictionary instead. Have an entry for each tag and specify allowed attributes for the tag as a set.
#         HINT: TEXT_ADDITIONAL_ATTRIBUTES = {"span": set(), "iframe": set()"}
# TEXT_ADDITIONAL_ATTRIBUTES = {
#     "*": {"allowfullscreen", "class", "frameborder", "scrolling"},
#     "span": set(),
#     "iframe": set(),
# }
TEXT_HTML_SANITIZE = True
TEXT_INLINE_EDITING = False

FILER_ENABLE_LOGGING = False
FILER_IMAGE_USE_ICON = True
FILER_ALLOW_REGULAR_USERS_TO_ADD_ROOT_FOLDERS = True
FILER_ENABLE_PERMISSIONS = False
FILER_IS_PUBLIC_DEFAULT = True
FILER_SUBJECT_LOCATION_IMAGE_DEBUG = True
FILER_DUMP_PAYLOAD = True
FILER_DEBUG = False

THUMBNAIL_PROCESSORS = (
    "easy_thumbnails.processors.colorspace",  # required to run django CMS
    "easy_thumbnails.processors.autocrop",  # required to run django CMS
    "filer.thumbnail_processors.scale_and_crop_with_subject_location",  # required to run django CMS
    "easy_thumbnails.processors.filters",  # required to run django CMS
    "easy_thumbnails.processors.background",
)
THUMBNAIL_HIGH_RESOLUTION = True  # required to run django CMS
THUMBNAIL_PROGRESSIVE = 100
THUMBNAIL_PRESERVE_EXTENSIONS = True

THUMBNAIL_OPTIMIZE_COMMAND = {
    "png": "/usr/bin/optipng {filename}",
    "gif": "/usr/bin/optipng {filename}",
    "jpeg": "/usr/bin/jpegoptim {filename}",
}
THUMBNAIL_DEBUG = FILER_DEBUG

##################### Repanier
# AUTH_USER_MODEL = 'auth.User'
AUTHENTICATION_BACKENDS = (
    "{}.auth_backend.RepanierAuthBackend".format(REPANIER_SETTINGS_VERSION),
)
# ADMIN_LOGIN = 'pi'
# ADMIN_PASSWORD = 'raspberry'
LOGIN_URL = "/repanier/go_repanier/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_URL = "/repanier/leave_repanier/"

##### From : django/conf/global_settings.py
STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
)

##################### DJANGO REST_FRAMEWORK
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "PAGE_SIZE": 10,
}

##################### DJANGO IMPORT EXPORT
IMPORT_EXPORT_USE_TRANSACTIONS = True

DATE_INPUT_FORMATS = (DJANGO_SETTINGS_DATE, "%d/%m/%Y", "%Y-%m-%d")
DATETIME_INPUT_FORMATS = (DJANGO_SETTINGS_DATETIME,)

##################### LOGGING
# Always defined (even when DJANGO_SETTINGS_LOGGING is False, where Django
# would otherwise fall back to DEFAULT_LOGGING with an unthrottled
# mail_admins handler): django.request errors are mailed to the admins at
# most once per error signature per hour, to protect the shared Brevo quota.
# The throttle dir must be writable by both repaad and www-data:
#   sudo install -d -o www-data -g www-data -m 2775 /var/tmp/repanier-error-throttle
REPANIER_ERROR_THROTTLE_DIR = "/var/tmp/repanier-error-throttle"
REPANIER_ERROR_THROTTLE_TTL = 3600  # seconds
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "handlers": {
        "throttled_mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "repanier.logging_handlers.ThrottledAdminEmailHandler",
        },
        # Cache degradation (SafeFileBasedCache) is a WARNING on recovery,
        # an ERROR on degradation: both are mailed at most once per hour per
        # event kind, so a broken cache dir never floods the Brevo quota.
        "throttled_mail_admins_cache": {
            "level": "WARNING",
            "filters": ["require_debug_false"],
            "class": "repanier.logging_handlers.ThrottledAdminEmailHandler",
        },
    },
    "loggers": {
        "django.request": {
            "handlers": ["throttled_mail_admins"],
            "level": "ERROR",
            "propagate": False,
        },
        "repanier.cache": {
            "handlers": ["throttled_mail_admins_cache"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}
if DJANGO_SETTINGS_LOGGING:
    LOGGING["formatters"] = {
        "console": {"format": "%(levelname)s %(name)s %(message)s"}
    }
    LOGGING["handlers"]["console"] = {
        "level": "DEBUG",  # DEBUG INFO WARNING ERROR CRITICAL
        "class": "logging.StreamHandler",
        "formatter": "console",
    }
    LOGGING["loggers"]["django.request"]["handlers"].append("console")
    LOGGING["loggers"]["django.request"]["level"] = "DEBUG"
    LOGGING["loggers"]["repanier.cache"]["handlers"].append("console")
    LOGGING["loggers"]["repanier.cache"]["level"] = "DEBUG"
    LOGGING["loggers"].update(
        {
            # "django.db.backends": {"level": "DEBUG", "handlers": ["console"]},
            REPANIER_SETTINGS_VERSION: {"level": "DEBUG", "handlers": ["console"]},
            # "django.template": {"level": "DEBUG", "handlers": ["console"]},
            "import_export": {
                "handlers": ["console"],
                "level": "DEBUG",
            },
        }
    )

####################### LANGUAGE

LANGUAGE_CODE = "fr"
LANGUAGES = [("fr", get_language_info("fr")["name_local"])]
CMS_LANGUAGES = {
    SITE_ID: [
        {
            "code": "fr",
            "name": get_language_info("fr")["name"],
            "public": True,
            "hide_untranslated": False,
        }
    ]
}
PARLER_DEFAULT_LANGUAGE_CODE = LANGUAGE_CODE
PARLER_LANGUAGES = {
    SITE_ID: ({"code": LANGUAGE_CODE},),
    "default": {
        "fallbacks": [LANGUAGE_CODE],  # defaults to PARLER_DEFAULT_LANGUAGE_CODE
        "hide_untranslated": False,  # the default; let .active_translations() return fallbacks too.
    },
}

if DJANGO_SETTINGS_LANGUAGE == "fr-nl":

    LANGUAGE_CODE = "fr"
    LANGUAGES = [
        ("fr", get_language_info("fr")["name_local"]),
        ("nl", get_language_info("nl")["name_local"]),
    ]
    CMS_LANGUAGES = {
        SITE_ID: [
            {
                "code": "fr",
                "name": get_language_info("fr")["name"],
                "public": True,
                "redirect_on_fallback": False,
                "hide_untranslated": False,
            },
            {
                "code": "nl",
                "name": get_language_info("nl")["name"],
                "fallbacks": ["en", LANGUAGE_CODE],
                "public": True,
            },
        ]
    }
    PARLER_DEFAULT_LANGUAGE_CODE = LANGUAGE_CODE
    PARLER_LANGUAGES = {
        SITE_ID: ({"code": "fr"}, {"code": "nl"}),
        "default": {"fallbacks": [LANGUAGE_CODE], "hide_untranslated": False},
    }

if DJANGO_SETTINGS_LANGUAGE == "fr-de-en-nl-sv":

    LANGUAGE_CODE = "fr"
    LANGUAGES = [
        ("fr", get_language_info("fr")["name_local"]),
        ("de", get_language_info("de")["name_local"]),
        ("en", get_language_info("en")["name_local"]),
        ("nl", get_language_info("nl")["name_local"]),
        ("sv", get_language_info("sv")["name_local"]),
    ]
    CMS_LANGUAGES = {
        SITE_ID: [
            {
                "code": "fr",
                "name": get_language_info("fr")["name"],
                "public": True,
                "redirect_on_fallback": False,
                "hide_untranslated": False,
            },
            {
                "code": "de",
                "name": get_language_info("de")["name"],
                "fallbacks": ["en", LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "en",
                "name": get_language_info("en")["name"],
                "fallbacks": ["de", LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "nl",
                "name": get_language_info("nl")["name"],
                "fallbacks": ["en", LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "sv",
                "name": get_language_info("sv")["name"],
                "fallbacks": ["en", "de", LANGUAGE_CODE],
                "public": True,
            },
        ]
    }
    PARLER_DEFAULT_LANGUAGE_CODE = LANGUAGE_CODE
    PARLER_LANGUAGES = {
        SITE_ID: (
            {"code": "fr"},
            {"code": "de"},
            {"code": "en"},
            {"code": "nl"},
            {"code": "sv"},
        ),
        "default": {"fallbacks": [LANGUAGE_CODE], "hide_untranslated": False},
    }

if DJANGO_SETTINGS_LANGUAGE == "fr-nl-de-en-it-es":

    LANGUAGE_CODE = "fr"
    LANGUAGES = [
        ("fr", get_language_info("fr")["name_local"]),
        ("nl", get_language_info("nl")["name_local"]),
        ("de", get_language_info("de")["name_local"]),
        ("en", get_language_info("en")["name_local"]),
        ("it", get_language_info("it")["name_local"]),
        ("es", get_language_info("es")["name_local"]),
    ]
    CMS_LANGUAGES = {
        SITE_ID: [
            {
                "code": "fr",
                "name": get_language_info("fr")["name"],
                "public": True,
                "redirect_on_fallback": False,
                "hide_untranslated": False,
            },
            {
                "code": "nl",
                "name": get_language_info("nl")["name"],
                "fallbacks": [LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "de",
                "name": get_language_info("de")["name"],
                "fallbacks": [LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "en",
                "name": get_language_info("en")["name"],
                "fallbacks": [LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "it",
                "name": get_language_info("it")["name"],
                "fallbacks": [LANGUAGE_CODE],
                "public": True,
            },
            {
                "code": "es",
                "name": get_language_info("es")["name"],
                "fallbacks": [LANGUAGE_CODE],
                "public": True,
            },
        ]
    }
    PARLER_DEFAULT_LANGUAGE_CODE = LANGUAGE_CODE
    PARLER_LANGUAGES = {
        SITE_ID: (
            {"code": "fr"},
            {"code": "nl"},
            {"code": "de"},
            {"code": "en"},
            {"code": "it"},
            {"code": "es"},
        ),
        "default": {"fallbacks": [LANGUAGE_CODE], "hide_untranslated": False},
    }

DJANGO_SETTINGS_MULTIPLE_LANGUAGE = len(LANGUAGES) > 1

###################### Django : Cache setup (https://docs.djangoproject.com/en/dev/topics/cache/)

if DEBUG:
    CACHE_MIDDLEWARE_ALIAS = "default"
    CACHE_MIDDLEWARE_SECONDS = 1

    CACHES = {
        "default": {
            "BACKEND": "repanier.cache.SafeFileBasedCache",
            "LOCATION": os.path.join(DJANGO_SETTINGS_CACHE, ALLOWED_HOSTS[0]),
            "TIMEOUT": 1,
            "OPTIONS": {"MAX_ENTRIES": 10000, "CULL_FREQUENCY": 3},
        }
    }
else:
    CACHE_MIDDLEWARE_ALIAS = "default"
    CACHE_MIDDLEWARE_SECONDS = 3600

    CACHES = {
        "default": {
            "BACKEND": "repanier.cache.SafeFileBasedCache",
            "LOCATION": os.path.join(DJANGO_SETTINGS_CACHE, ALLOWED_HOSTS[0]),
            "TIMEOUT": 3000,
            "OPTIONS": {"MAX_ENTRIES": 10000, "CULL_FREQUENCY": 3},
        }
    }

######################## CMS

if DEBUG:
    CMS_CACHE_DURATIONS = {
        "content": 1,  # default 60
        "menus": 1,  # default 3600
        "permissions": 1,  # default: 3600
    }
else:
    CMS_CACHE_DURATIONS = {
        "content": 60,  # default 60
        "menus": 60,  # default 3600
        "permissions": 3600,  # default: 3600
    }

# CMS_CACHE_PREFIX = "cms"
CMS_TEMPLATE_HOME = "cms_home.html"
CMS_TEMPLATE_PAGE = "cms_page.html"
CMS_TEMPLATE_SUB_PAGE = "cms_subpage.html"
CMS_TEMPLATES = (
    (CMS_TEMPLATE_SUB_PAGE, gettext("Internal page with menu on left")),
    (CMS_TEMPLATE_PAGE, gettext("Internal page")),
    (CMS_TEMPLATE_HOME, gettext("Home page")),
)
CMS_TEMPLATE_INHERITANCE = False

CMS_PAGE_CACHE = True
CMS_PLACEHOLDER_CACHE = True
CMS_PLUGIN_CACHE = True
CMS_TOOLBAR_ANONYMOUS_ON = False
CMS_TOOLBAR_HIDE = False
CMS_PAGE_WIZARD_DEFAULT_TEMPLATE = CMS_TEMPLATE_SUB_PAGE
CMS_PAGE_WIZARD_CONTENT_PLACEHOLDER = "subpage_content"

CMS_TEMPLATE_HOME_HERO = """
<h3>Lorem ipsum</h3>
<p>Lorem ipsum.</p>
<p class="text-muted">Lorem ipsum.</p>
<h3>Lorem ipsum</h3>
<p class="text-muted">Lorem ipsum.</p>
"""

CMS_TEMPLATE_HOME_COL_1 = """
<div class="card border-info mb-3">
    <div class="card-header bg-info text-dark"><h4>Lorem ipsum</h4></div>
    <div class="card-body bg-white">
        <ul class="list-group list-group-flush">
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
        </ul>
    </div>
</div>
"""

CMS_TEMPLATE_HOME_COL_2 = """
<div class="card border-danger mb-3">
    <div class="card-header bg-danger text-white"><h4>Lorem ipsum</h4></div>
    <div class="card-body bg-white">
        <ul class="list-group list-group-flush">
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
        </ul>
    </div>
</div>
"""

CMS_TEMPLATE_HOME_COL_3 = """
<div class="card border-warning mb-3">
    <div class="card-header bg-warning text-dark"><h4>Lorem ipsum</h4></div>
    <div class="card-body bg-white">
        <ul class="list-group list-group-flush">
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
            <li class="list-group-item bg-white text-dark">Lorem ipsum.</li>
        </ul>
    </div>
</div>
"""

CMS_TEMPLATE_FOOTER = """
Lorem ipsum dolor sit amet
"""

CMS_PLACEHOLDER_CONF = {
    "home-hero": {
        "name": gettext("Hero"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "default_plugins": [
            {"plugin_type": "TextPlugin", "values": {"body": CMS_TEMPLATE_HOME_HERO}}
        ],
    },
    "home-col-1": {
        "name": gettext("Column 1"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "default_plugins": [
            {"plugin_type": "TextPlugin", "values": {"body": CMS_TEMPLATE_HOME_COL_1}}
        ],
    },
    "home-col-2": {
        "name": gettext("Column 2"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "default_plugins": [
            {"plugin_type": "TextPlugin", "values": {"body": CMS_TEMPLATE_HOME_COL_2}}
        ],
    },
    "home-col-3": {
        "name": gettext("Column 3"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "default_plugins": [
            {"plugin_type": "TextPlugin", "values": {"body": CMS_TEMPLATE_HOME_COL_3}}
        ],
    },
    "subpage_content": {
        "name": gettext("Content"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "default_plugins": [
            {
                "plugin_type": "TextPlugin",
                "values": {
                    "body": """
                        <p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed luctus tortor quis imperdiet egestas. Proin mollis sem ipsum, nec facilisis nibh cursus eu. Sed convallis cursus venenatis. Maecenas rutrum, elit ut ornare lobortis, mi dolor placerat elit, at laoreet sapien urna vitae arcu. Phasellus consectetur tincidunt ullamcorper. Sed et enim at lacus cursus rhoncus. Vestibulum porttitor velit non ante ullamcorper, ut gravida ipsum vestibulum. Aenean sed condimentum nisi. Quisque sagittis mauris non leo tincidunt vulputate. Ut euismod ante purus, sed pulvinar nisl volutpat quis. Maecenas consequat mi vitae libero egestas varius. Nam in tempor augue, sit amet pulvinar purus.</p>
                        <p>Vestibulum sed elit mollis, dapibus ligula in, ultricies purus. Proin fermentum blandit ultrices. Suspendisse vitae nisi mollis, viverra ipsum vitae, adipiscing lorem. Curabitur vestibulum orci felis, nec pretium arcu elementum a. Curabitur blandit fermentum tellus at consequat. Sed eget tempor elit. Donec in elit purus.</p>
                        <p>Morbi vulputate dolor sed nibh ullamcorper, eget molestie justo adipiscing. Fusce faucibus vel quam eu ultrices. Sed aliquet fringilla tristique. Vestibulum sit amet nunc tincidunt turpis tristique ullamcorper. Nam tempor mi felis, ac vulputate quam varius eget. Nunc blandit nulla vel metus lacinia, sit amet posuere lectus viverra. Praesent vel tortor facilisis, imperdiet orci sed, auctor erat.</p>
                        """
                },
            }
        ],
    },
    "footer": {
        "name": gettext("Footer"),
        "plugins": ["TextPlugin"],
        "text_only_plugins": text_only_plugins,
        "limits": {"TextPlugin": 1},
        "default_plugins": [
            {"plugin_type": "TextPlugin", "values": {"body": CMS_TEMPLATE_FOOTER}}
        ],
    },
}
