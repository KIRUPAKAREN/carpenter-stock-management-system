from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import OwnerProfile, UserProfile

User = get_user_model()


class DocumentDraftPageTests(TestCase):
    def setUp(self):
        user = User.objects.create_user(
            username='owner@example.com',
            email='owner@example.com',
            password='StrongWorkshopPass#2026',
        )
        UserProfile.objects.create(
            user=user,
            role=UserProfile.ROLE_OWNER,
            full_name='Ramesh Sharma',
            phone_number='+919876543210',
        )
        OwnerProfile.objects.create(
            user=user,
            shop_name='Oak & Pine Carpentry',
            shop_address='42 Timber Market Road, Pune 411002',
            gst_number='27ABCDE1234F1Z5',
        )
        self.client.force_login(user)

    def test_quotation_and_invoice_pages_render_draft_builder(self):
        quotation = self.client.get(reverse('sales:index'))
        self.assertEqual(quotation.status_code, 200)
        self.assertContains(quotation, 'Create a Quotation')
        self.assertContains(quotation, 'data-document-builder')
        self.assertContains(quotation, 'Print Quotation Draft')
        self.assertContains(quotation, 'Draft only.')
        self.assertNotContains(quotation, 'data-share-invoice')

        invoice = self.client.get(reverse('invoices:index'))
        self.assertEqual(invoice.status_code, 200)
        self.assertContains(invoice, 'Create an Invoice Draft')
        self.assertContains(invoice, 'Print Invoice Draft')
        self.assertContains(invoice, 'Oak &amp; Pine Carpentry')
