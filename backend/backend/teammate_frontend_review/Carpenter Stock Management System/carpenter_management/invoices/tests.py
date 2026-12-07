from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import OwnerProfile, UserProfile

User = get_user_model()


class InvoiceWhatsAppShareTemplateTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            username="invoice-owner@example.com",
            email="invoice-owner@example.com",
            password="StrongWorkshopPass#2026",
        )
        UserProfile.objects.create(
            user=user,
            role=UserProfile.ROLE_OWNER,
            full_name="Invoice Owner",
            phone_number="+919876543210",
        )
        OwnerProfile.objects.create(
            user=user,
            shop_name="Oak Carpentry",
            shop_address="Pune",
            gst_number="27ABCDE1234F1Z5",
        )
        self.client.force_login(user)

    def test_invoice_preview_explains_whatsapp_pdf_sharing(self):
        response = self.client.get(reverse("invoices:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-share-invoice')
        self.assertContains(response, "Share via WhatsApp")
        self.assertContains(response, "Draft reference:")
        self.assertContains(response, "you must attach it manually")
        self.assertContains(response, "Internet is required for delivery")
