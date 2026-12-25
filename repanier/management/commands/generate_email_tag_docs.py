"""Regenerate the e-mail tag tables of the admin guides from the tag registry.

Rewrites the block between ``<!-- email-tag-docs:begin -->`` and
``<!-- email-tag-docs:end -->`` in each ``docs/admin-guide/<lang>.md`` with
the tables rendered from ``repanier.email.tags`` in that language.

Usage:
    python manage.py generate_email_tag_docs            # rewrite all guides
    python manage.py generate_email_tag_docs --check      # CI: exit 1 if stale
    python manage.py generate_email_tag_docs --lang fr    # one language only
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import translation

from repanier.email.tag_docs import (
    BEGIN_MARKER,
    END_MARKER,
    extract_marked_block,
    render_tag_docs,
    replace_marked_block,
)

DOCS_DIR = Path(__file__).resolve().parents[3] / "docs" / "admin-guide"


class Command(BaseCommand):
    help = "Regenerate the e-mail tag tables of docs/admin-guide/*.md from the tag registry."

    def add_arguments(self, parser):
        parser.add_argument(
            "--check",
            action="store_true",
            help="Do not write; exit with code 1 if a guide is out of sync.",
        )
        parser.add_argument(
            "--lang",
            action="append",
            default=[],
            help="Restrict to these language codes (repeatable). Default: all guides found.",
        )

    def handle(self, *args, **options):
        if not DOCS_DIR.is_dir():
            raise CommandError("docs dir not found: {}".format(DOCS_DIR))
        langs = options["lang"] or sorted(
            p.stem for p in DOCS_DIR.glob("*.md") if p.stem != "README"
        )
        stale = []
        for lang in langs:
            path = DOCS_DIR / "{}.md".format(lang)
            if not path.is_file():
                raise CommandError("guide not found: {}".format(path))
            content = path.read_text(encoding="utf-8")
            if BEGIN_MARKER not in content or END_MARKER not in content:
                raise CommandError(
                    "markers missing in {} (add {} / {})".format(
                        path, BEGIN_MARKER, END_MARKER
                    )
                )
            with translation.override(lang):
                expected = render_tag_docs()
            if extract_marked_block(content) == expected:
                self.stdout.write("{}: up to date".format(path.name))
                continue
            if options["check"]:
                stale.append(path.name)
                self.stdout.write("{}: OUT OF SYNC".format(path.name))
                continue
            path.write_text(replace_marked_block(content, expected), encoding="utf-8")
            self.stdout.write("{}: regenerated".format(path.name))
        if options["check"] and stale:
            raise CommandError(
                "out of sync (run generate_email_tag_docs): {}".format(", ".join(stale))
            )
