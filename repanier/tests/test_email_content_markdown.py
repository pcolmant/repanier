from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.utils.safestring import mark_safe

from repanier.email.email_content import (
    compile_markdown_email_source,
    normalize_mailto_links,
    render_config_email,
)


class EmailMarkdownRenderingTests(SimpleTestCase):
    def test_mailto_query_string_is_stripped(self):
        src = 'Contact: <a href="mailto:romuald.wille@gmail.com?subject=Demande">mail</a>'
        out = normalize_mailto_links(src)
        self.assertIn('href="mailto:romuald.wille@gmail.com"', out)
        self.assertNotIn("subject=", out)

    def test_plain_mailto_query_string_is_stripped(self):
        out = normalize_mailto_links("mailto:test@example.com?subject=Hello")
        self.assertEqual(out, "mailto:test@example.com")

    def test_django_tokens_survive_markdown_and_template_render(self):
        src = (
            "Bonjour {{ long_basket_name }},\n\n"
            "{% if order_empty %}Rien{% else %}Commande prête{% endif %}\n\n"
            "Lien: {{ permanence_link }}"
        )
        html = compile_markdown_email_source(src)
        self.assertIn("{{ long_basket_name }}", html)
        self.assertIn("{% if order_empty %}", html)
        self.assertIn("{% endif %}", html)

        rendered = Template(html).render(
            Context(
                {
                    "long_basket_name": "Alice",
                    "order_empty": False,
                    "permanence_link": mark_safe('<a href="https://ex.test/p">Permanence</a>'),
                }
            )
        )
        self.assertIn("Alice", rendered)
        self.assertIn("Commande prête", rendered)
        self.assertNotIn("Rien", rendered)
        self.assertIn('<a href="https://ex.test/p">Permanence</a>', rendered)

    def test_html_variable_is_not_escaped_when_marked_safe(self):
        src = "Voir {{ permanence_link }}"
        rendered = render_config_email(
            src,
            {"permanence_link": mark_safe('<a href="https://ex.test">ici</a>')},
        )
        self.assertIn('<a href="https://ex.test">ici</a>', rendered)
        self.assertNotIn("&lt;a ", rendered)

    def test_text_variable_is_escaped_by_django_template(self):
        src = "Nom: {{ name }}"
        rendered = render_config_email(src, {"name": "<script>x</script>"})
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", rendered)
        self.assertNotIn("<script>x</script>", rendered)

    def test_markdown_basic_formatting(self):
        src = "**gras**\n\n- un\n- deux\n\n[Lien](https://example.com)"
        html = render_config_email(src, {})
        self.assertIn("<strong>gras</strong>", html)
        self.assertIn("<li>un</li>", html)
        self.assertIn('href="https://example.com"', html)

    def test_if_else_endif_multiline(self):
        src = """Bonjour {{ name }}

{% if order_empty %}
Aucun achat.
{% else %}
Merci pour votre commande.
{% endif %}

{{ signature }}"""
        rendered = render_config_email(
            src,
            {
                "name": "Prod",
                "order_empty": True,
                "signature": mark_safe("<p>Sig</p>"),
            },
        )
        self.assertIn("Aucun achat.", rendered)
        self.assertNotIn("Merci pour votre commande.", rendered)
        self.assertIn("<p>Sig</p>", rendered)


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
        cfg.offer_customer_mail_v2 = 'Écrivez à [mail](mailto:test@example.com?subject=Hello)'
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
