from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import OwnerProfile, UserProfile

User = get_user_model()


class ShopProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='owner@example.com',
            email='owner@example.com',
            password='StrongWorkshopPass#2026',
        )
        self.user_profile = UserProfile.objects.create(
            user=self.user,
            role=UserProfile.ROLE_OWNER,
            full_name='Ramesh Sharma',
            phone_number='+919876543210',
        )
        self.owner_profile = OwnerProfile.objects.create(
            user=self.user,
            shop_name='Oak & Pine Carpentry',
            shop_address='42 Timber Market Road, Pune 411002',
            gst_number='27ABCDE1234F1Z5',
        )
        self.client.force_login(self.user)

    def test_owner_can_update_existing_shop_and_contact_details(self):
        response = self.client.post(
            reverse('shop:index'),
            {
                'shop_name': 'Oak & Pine Workshop',
                'owner_name': 'Ramesh Kumar Sharma',
                'phone_number': '+91 98765 43211',
                'shop_address': '15 Carpenter Lane, Pune 411003',
                'gst_number': '27ABCDE1234F1Z5',
            },
        )

        self.assertRedirects(response, reverse('shop:index'))
        self.owner_profile.refresh_from_db()
        self.user_profile.refresh_from_db()
        self.user.refresh_from_db()
        self.assertEqual(self.owner_profile.shop_name, 'Oak & Pine Workshop')
        self.assertEqual(self.owner_profile.shop_address, '15 Carpenter Lane, Pune 411003')
        self.assertEqual(self.user_profile.full_name, 'Ramesh Kumar Sharma')
        self.assertEqual(self.user_profile.phone_number, '+919876543211')
        self.assertEqual(self.user.first_name, 'Ramesh Kumar Sharma')

    def test_invalid_shop_details_are_reported_without_saving(self):
        response = self.client.post(
            reverse('shop:index'),
            {
                'shop_name': 'Oak & Pine Workshop',
                'owner_name': 'Ramesh Sharma',
                'phone_number': 'not-a-phone',
                'shop_address': '42 Timber Market Road, Pune 411002',
                'gst_number': 'not-a-gstin',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter a valid phone number')
        self.assertContains(response, 'Enter a valid 15-character GST number')
        self.owner_profile.refresh_from_db()
        self.user_profile.refresh_from_db()
        self.assertEqual(self.owner_profile.shop_name, 'Oak & Pine Carpentry')
        self.assertEqual(self.user_profile.phone_number, '+919876543210')
