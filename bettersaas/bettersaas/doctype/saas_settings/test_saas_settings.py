# Copyright (c) 2023, OneHash and Contributors
# See license.txt

from unittest import TestCase
from unittest.mock import patch

from bettersaas.bettersaas.doctype.saas_settings import saas_settings


class TestSaaSSettings(TestCase):
    @patch.object(saas_settings.stripe.Invoice, "list")
    def test_payment_page_url_uses_current_open_invoice(self, list_invoices):
        list_invoices.return_value = {
            "data": [
                {
                    "status": "open",
                    "amount_remaining": 1200,
                    "hosted_invoice_url": "https://invoice.stripe.com/current",
                }
            ]
        }
        site_config = {"country": "US", "subscription_id": "sub_current"}

        with patch.object(
            saas_settings.frappe,
            "conf",
            saas_settings.frappe._dict({
                "stripe_api_version": "2024-06-20",
                "stripe_secret_key": "sk_us",
                "stripe_secret_key_in": "sk_in",
            }),
        ):
            payment_url = saas_settings.get_payment_page_url(
                "example.onehash.ai", site_config
            )

        self.assertEqual(payment_url, "https://invoice.stripe.com/current")
        list_invoices.assert_called_once_with(
            subscription="sub_current",
            status="open",
            limit=100,
        )
        self.assertEqual(saas_settings.stripe.api_key, "sk_us")

    @patch.object(saas_settings.stripe.Invoice, "list")
    def test_payment_page_url_rejects_non_payable_invoices(self, list_invoices):
        list_invoices.return_value = {
            "data": [
                {
                    "status": "uncollectible",
                    "amount_remaining": 1200,
                    "hosted_invoice_url": "https://invoice.stripe.com/uncollectible",
                },
                {
                    "status": "void",
                    "amount_remaining": 1200,
                    "hosted_invoice_url": "https://invoice.stripe.com/void",
                },
                {
                    "status": "paid",
                    "amount_remaining": 0,
                    "hosted_invoice_url": "https://invoice.stripe.com/paid",
                },
                {
                    "status": "open",
                    "amount_remaining": 0,
                    "hosted_invoice_url": "https://invoice.stripe.com/zero",
                },
            ]
        }

        with patch.object(
            saas_settings.frappe,
            "conf",
            saas_settings.frappe._dict({
                "stripe_api_version": "2024-06-20",
                "stripe_secret_key": "sk_us",
                "stripe_secret_key_in": "sk_in",
            }),
        ):
            payment_url = saas_settings.get_payment_page_url(
                "example.onehash.ai",
                {"country": "IN", "subscription_id": "sub_current"},
            )

        self.assertIsNone(payment_url)
        self.assertEqual(saas_settings.stripe.api_key, "sk_in")

    @patch.object(saas_settings.frappe, "log_error")
    @patch.object(saas_settings.stripe.Invoice, "list")
    def test_payment_page_url_omits_stale_link_on_stripe_failure(
        self, list_invoices, log_error
    ):
        list_invoices.side_effect = RuntimeError("Stripe unavailable")

        with patch.object(
            saas_settings.frappe,
            "conf",
            saas_settings.frappe._dict({
                "stripe_api_version": "2024-06-20",
                "stripe_secret_key": "sk_us",
                "stripe_secret_key_in": "sk_in",
            }),
        ):
            payment_url = saas_settings.get_payment_page_url(
                "example.onehash.ai",
                {"country": "US", "subscription_id": "sub_current"},
            )

        self.assertIsNone(payment_url)
        log_error.assert_called_once()

    @patch.object(saas_settings.frappe, "log_error")
    def test_payment_page_url_omits_link_when_stripe_is_not_configured(
        self, log_error
    ):
        with patch.object(
            saas_settings.frappe,
            "conf",
            saas_settings.frappe._dict(),
        ):
            payment_url = saas_settings.get_payment_page_url(
                "example.onehash.ai",
                {"country": "US", "subscription_id": "sub_current"},
            )

        self.assertIsNone(payment_url)
        log_error.assert_called_once()

    @patch.object(saas_settings.stripe.Invoice, "list")
    def test_payment_page_url_requires_subscription(self, list_invoices):
        self.assertIsNone(
            saas_settings.get_payment_page_url(
                "example.onehash.ai", {"country": "US"}
            )
        )
        list_invoices.assert_not_called()
