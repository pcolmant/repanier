"""Tests for repanier.email.tags: the single source of truth for e-mail tags."""

from django.test import SimpleTestCase

from repanier.email import tags
from repanier.email.tags import (
    DEPRECATED_ALIASES,
    EMAIL_TAGS,
    OFFER_CUSTOMER_MAIL,
    ORDER_CUSTOMER_MAIL,
    ORDER_PRODUCER_MAIL,
    ORDER_STAFF_MAIL,
    TOLERATED_EMPTY_TAGS,
    canonical_name,
    ensure_required_placeholders,
    required_tags,
    tags_for,
    tags_in_source,
    unknown_tags,
    variable_names,
)

ALL_MAIL_TYPES = [OFFER_CUSTOMER_MAIL, ORDER_CUSTOMER_MAIL, ORDER_STAFF_MAIL, ORDER_PRODUCER_MAIL]


class RegistrySanityTests(SimpleTestCase):
    def test_names_unique_per_mail_type(self):
        for mail_type in ALL_MAIL_TYPES:
            names = [t.name for t in tags_for(mail_type)]
            self.assertEqual(len(names), len(set(names)), mail_type)

    def test_every_mail_type_has_a_signature(self):
        for mail_type in ALL_MAIL_TYPES:
            self.assertIn("signature", [t.name for t in tags_for(mail_type)])

    def test_required_tags_have_valid_ensure(self):
        for mail_type in ALL_MAIL_TYPES:
            for tag in required_tags(mail_type):
                self.assertIn(tag.ensure, (tags.ENSURE_PREPEND, tags.ENSURE_BEFORE_SIGNATURE, tags.ENSURE_APPEND))

    def test_deprecated_aliases_point_to_existing_canonical_names(self):
        for alias, target in DEPRECATED_ALIASES.items():
            self.assertIn(target, {t.name for tags in EMAIL_TAGS.values() for t in tags})

    def test_tolerated_empty_not_in_registry(self):
        # Removed tags must not reappear as usable tags.
        for mail_type in ALL_MAIL_TYPES:
            self.assertFalse(TOLERATED_EMPTY_TAGS & {t.name for t in tags_for(mail_type)})

    def test_variable_names_include_aliases(self):
        names = variable_names(ORDER_CUSTOMER_MAIL)
        self.assertIn("name", names)
        self.assertIn("basket_name", names)
        self.assertIn("long_basket_name", names)  # deprecated alias
        self.assertIn("short_basket_name", names)


class EnsureRequiredPlaceholdersTests(SimpleTestCase):
    def test_missing_required_tags_are_inserted(self):
        out = ensure_required_placeholders("<p>Bonjour</p>", OFFER_CUSTOMER_MAIL)
        for tag in required_tags(OFFER_CUSTOMER_MAIL):
            self.assertIn("{{ %s }}" % tag.name, out)

    def test_present_tags_are_not_duplicated(self):
        src = "{{ permanence_link }}\n{{ signature }}"
        out = ensure_required_placeholders(src, OFFER_CUSTOMER_MAIL)
        self.assertEqual(out.count("{{ permanence_link }}"), 1)
        self.assertEqual(out.count("{{ signature }}"), 1)
        # exports_link / reminder_link inserted before the signature
        self.assertLess(out.index("{{ exports_link }}"), out.index("{{ signature }}"))

    def test_ensure_prepend(self):
        out = ensure_required_placeholders("<p>x</p>", ORDER_PRODUCER_MAIL)
        self.assertTrue(out.startswith("{{ order_download_link }}"))

    def test_before_signature_position(self):
        src = "<p>corps</p>\n{{signature}}"
        out = ensure_required_placeholders(src, OFFER_CUSTOMER_MAIL)
        # compact {{signature}} form is also detected (and normalized to {{ signature }})
        self.assertLess(out.index("{{ reminder_link }}"), out.index("{{ signature }}"))

    def test_idempotent(self):
        src = "<p>Bonjour</p>"
        once = ensure_required_placeholders(src, OFFER_CUSTOMER_MAIL)
        twice = ensure_required_placeholders(once, OFFER_CUSTOMER_MAIL)
        self.assertEqual(once, twice)


class TagDetectionTests(SimpleTestCase):
    def test_tags_in_source_handles_spacing(self):
        self.assertEqual(tags_in_source("{{name}} {{ basket_name }}"), ["name", "basket_name"])

    def test_unknown_tags_detected(self):
        src = "{{ name }} {{ bogus_tag }} {{ last_balance }}"
        self.assertEqual(unknown_tags(src, ORDER_CUSTOMER_MAIL), ["bogus_tag"])

    def test_tolerated_empty_not_reported_as_unknown(self):
        src = "{{ last_balance }}"
        self.assertEqual(unknown_tags(src, ORDER_CUSTOMER_MAIL), [])

    def test_canonical_name(self):
        self.assertEqual(canonical_name("long_basket_name", ORDER_CUSTOMER_MAIL), "name")
        self.assertEqual(canonical_name("name", ORDER_CUSTOMER_MAIL), "name")
        self.assertIsNone(canonical_name("bogus", ORDER_CUSTOMER_MAIL))
        self.assertEqual(canonical_name("long_profile_name", ORDER_PRODUCER_MAIL), "name")
