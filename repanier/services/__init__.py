"""Business services of Repanier.

A service is a module of business logic extracted - or written from
scratch - outside of the big core modules (models/, admin/, task/,
xlsx/, tools.py), so the core files stay stable and the logic stays
unit-testable on its own.

The rules of this package:

- a service may read the core models and call the core tools, but it
  never writes to the session/cache of others, and it imports the
  models lazily inside the functions when needed to avoid circular
  imports (the convention of the core);
- a service exposes plain functions with explicit parameters: no
  mutable global state, the site configuration is read through
  ``AccountingPolicy`` or the ``REPANIER_SETTINGS_*`` settings;
- backward compatibility is kept by re-exporting the moved names from
  their original module (``from repanier.tools import ...`` keeps
  working) until every caller is migrated.
"""
