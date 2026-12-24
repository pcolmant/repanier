from django.test import TestCase, SimpleTestCase

from repanier.email.email_content import normalize_mailto_links


class MailtoNormalizationTests(SimpleTestCase):
    def test_mailto_query_string_is_stripped(self):
        src = 'Contact: <a href="mailto:romuald.wille@gmail.com?subject=Demande">mail</a>'
        out = normalize_mailto_links(src)
        self.assertIn('href="mailto:romuald.wille@gmail.com"', out)
        self.assertNotIn("subject=", out)

    def test_plain_mailto_query_string_is_stripped(self):
        out = normalize_mailto_links("mailto:test@example.com?subject=Hello")
        self.assertEqual(out, "mailto:test@example.com")


class ConfigEmailCleanTests(TestCase):
    def setUp(self):
        from repanier.models.configuration import Configuration

        Configuration.objects.create(
            group_name="Test Group",
            name="100",
            bank_account="BE99 9999 9999 9999",
            currency="100",
        )

    def test_clean_normalizes_mailto_querystring(self):
        from repanier.models.configuration import Configuration

        cfg = Configuration.objects.first()
        self.assertIsNotNone(cfg)
        cfg.offer_customer_mail_v2 = 'Écrivez à <a href="mailto:test@example.com?subject=Hello">mail</a>'
        cfg.clean()
        self.assertIn("mailto:test@example.com", cfg.offer_customer_mail_v2)
        self.assertNotIn("subject=", cfg.offer_customer_mail_v2)

    def test_clean_rejects_broken_django_template(self):
        from django.core.exceptions import ValidationError
        from repanier.models.configuration import Configuration

        cfg = Configuration.objects.first()
        cfg.offer_customer_mail_v2 = "{% if x %}oops"
        with self.assertRaises(ValidationError):
            cfg.clean()
