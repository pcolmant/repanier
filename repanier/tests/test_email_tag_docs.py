from pathlib import Path

from django.test import SimpleTestCase
from django.utils import translation

from repanier.email.tag_docs import (
    BEGIN_MARKER,
    END_MARKER,
    extract_marked_block,
    render_tag_docs,
    replace_marked_block,
)
from repanier.email.tags import EMAIL_TAGS, TOLERATED_EMPTY_TAGS, tags_for

DOCS_DIR = Path(__file__).resolve().parents[2] / "docs" / "admin-guide"
LANGS = ["de", "en", "es", "fr", "it", "nl"]


class EmailTagDocsSyncTests(SimpleTestCase):
    """The marked block of every admin guide must equal the registry render."""

    def test_guides_are_in_sync_with_the_registry(self):
        for lang in LANGS:
            path = DOCS_DIR / "{}.md".format(lang)
            with self.subTest(lang=lang):
                self.assertTrue(path.is_file(), path)
                content = path.read_text(encoding="utf-8")
                self.assertIn(BEGIN_MARKER, content)
                self.assertIn(END_MARKER, content)
                with translation.override(lang):
                    expected = render_tag_docs()
                self.assertEqual(extract_marked_block(content), expected)

    def test_generated_block_covers_the_whole_registry(self):
        with translation.override("en"):
            block = render_tag_docs()
        for mail_type, tags in EMAIL_TAGS.items():
            for tag in tags:
                self.assertIn("{{{{ {} }}}}".format(tag.name), block)
        for tag in TOLERATED_EMPTY_TAGS:
            self.assertIn("{{{{ {} }}}}".format(tag), block)
        # every mail type gets a section header
        self.assertEqual(block.count("#### "), len(EMAIL_TAGS))

    def test_replace_marked_block_roundtrip(self):
        content = "before\n" + BEGIN_MARKER + "\nold\n" + END_MARKER + "\nafter\n"
        with translation.override("en"):
            block = render_tag_docs()
        replaced = replace_marked_block(content, block)
        self.assertTrue(replaced.startswith("before\n" + BEGIN_MARKER + "\n"))
        self.assertTrue(replaced.endswith(END_MARKER + "\nafter\n"))
        self.assertEqual(extract_marked_block(replaced), block)

    def test_all_registry_tags_have_a_description(self):
        for mail_type in EMAIL_TAGS:
            for tag in tags_for(mail_type):
                self.assertTrue(str(tag.description), tag.name)
