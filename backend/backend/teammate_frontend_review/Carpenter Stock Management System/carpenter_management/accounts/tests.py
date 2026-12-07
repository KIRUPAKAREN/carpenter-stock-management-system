from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import CustomerProfile, OwnerProfile, UserProfile

User = get_user_model()


class AccountsAuthTests(TestCase):
    def setUp(self):
        self.owner_data = {
            'owner_name': 'Ramesh Sharma',
            'shop_name': 'Oak & Pine Carpentry',
            'email': 'owner@example.com',
            'phone_number': '+919876543210',
            'gst_number': '27ABCDE1234F1Z5',
            'shop_address': '42 Timber Market Road, Pune 411002',
            'password': 'StrongWorkshopPass#2026',
            'confirm_password': 'StrongWorkshopPass#2026',
        }
        self.customer_data = {
            'customer_name': 'Anita Verma',
            'email': 'customer@example.com',
            'phone_number': '9123456789',
            'password': 'StrongCustomerPass#2026',
            'confirm_password': 'StrongCustomerPass#2026',
        }

    def test_owner_registration_creates_profiles_hashes_password_and_redirects(self):
        response = self.client.post(
            reverse('accounts:owner_register'),
            data=self.owner_data,
        )
        self.assertRedirects(response, reverse('accounts:owner_dashboard'))

        user = User.objects.get(email='owner@example.com')
        self.assertNotEqual(user.password, self.owner_data['password'])
        self.assertTrue(user.check_password(self.owner_data['password']))
        self.assertEqual(user.profile.role, UserProfile.ROLE_OWNER)
        self.assertEqual(user.profile.full_name, 'Ramesh Sharma')
        self.assertEqual(user.owner_profile.shop_name, 'Oak & Pine Carpentry')
        self.assertEqual(user.owner_profile.gst_number, '27ABCDE1234F1Z5')
        self.assertEqual(
            user.owner_profile.shop_address,
            '42 Timber Market Road, Pune 411002',
        )

        # Profile and dashboard display owner details
        dash_resp = self.client.get(reverse('accounts:owner_dashboard'))
        self.assertContains(dash_resp, '42 Timber Market Road, Pune 411002')
        profile_resp = self.client.get(reverse('accounts:profile'))
        self.assertContains(profile_resp, 'Oak &amp; Pine Carpentry')
        self.assertContains(profile_resp, '27ABCDE1234F1Z5')

    def test_owner_registration_validation_errors(self):
        bad_data = dict(
            self.owner_data,
            gst_number='INVALIDGST',
            shop_address='',
            confirm_password='MismatchPassword123!',
        )
        response = self.client.post(reverse('accounts:owner_register'), data=bad_data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Enter a valid 15-character GST number')
        self.assertContains(response, 'Passwords do not match.')
        self.assertContains(response, 'This field is required.')
        self.assertEqual(OwnerProfile.objects.count(), 0)

    def test_customer_registration_creates_profile_and_redirects(self):
        response = self.client.post(
            reverse('accounts:customer_register'),
            data=self.customer_data,
        )
        self.assertRedirects(response, reverse('accounts:customer_dashboard'))

        user = User.objects.get(email='customer@example.com')
        self.assertTrue(user.check_password(self.customer_data['password']))
        self.assertEqual(user.profile.role, UserProfile.ROLE_CUSTOMER)
        self.assertEqual(user.profile.full_name, 'Anita Verma')
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())

    def test_duplicate_email_phone_and_gst_rejected(self):
        self.client.post(reverse('accounts:owner_register'), data=self.owner_data)
        self.client.post(reverse('accounts:logout'))

        dup_owner = dict(self.owner_data, owner_name='Another Owner')
        resp = self.client.post(reverse('accounts:owner_register'), data=dup_owner)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'An account with this email address already exists.')
        self.assertContains(resp, 'An account with this phone number already exists.')
        self.assertContains(resp, 'This GST number is already registered with another shop.')

        self.client.post(reverse('accounts:customer_register'), data=self.customer_data)
        self.client.post(reverse('accounts:logout'))

        dup_customer = dict(self.customer_data, customer_name='Another Customer')
        response = self.client.post(reverse('accounts:customer_register'), data=dup_customer)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email address already exists.')
        self.assertContains(response, 'An account with this phone number already exists.')

    def test_role_login_isolation_and_dashboard_redirect(self):
        self.client.post(reverse('accounts:owner_register'), data=self.owner_data)
        self.client.post(reverse('accounts:logout'))
        self.client.post(reverse('accounts:customer_register'), data=self.customer_data)
        self.client.post(reverse('accounts:logout'))

        # Customer cannot log in via Owner login portal
        resp = self.client.post(
            reverse('accounts:owner_login'),
            data={
                'email': self.customer_data['email'],
                'password': self.customer_data['password'],
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'registered as a Customer')

        # Owner cannot log in via Customer login portal
        resp = self.client.post(
            reverse('accounts:customer_login'),
            data={
                'email': self.owner_data['email'],
                'password': self.owner_data['password'],
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'registered as a Shop Owner')

        # Valid Customer login redirects to Customer dashboard
        resp = self.client.post(
            reverse('accounts:customer_login'),
            data={
                'email': self.customer_data['email'],
                'password': self.customer_data['password'],
            },
        )
        self.assertRedirects(resp, reverse('accounts:customer_dashboard'))
        self.assertRedirects(
            self.client.get(reverse('dashboard')),
            reverse('accounts:customer_dashboard'),
        )
        self.client.post(reverse('accounts:logout'))

        # Valid Owner login redirects to Owner dashboard
        resp = self.client.post(
            reverse('accounts:owner_login'),
            data={
                'email': self.owner_data['email'],
                'password': self.owner_data['password'],
            },
        )
        self.assertRedirects(resp, reverse('accounts:owner_dashboard'))
        self.assertRedirects(
            self.client.get(reverse('dashboard')),
            reverse('accounts:owner_dashboard'),
        )

    def test_protected_pages_block_unauthorized_roles_and_anonymous_users(self):
        # Anonymous users redirected to accounts portal
        for url_name in [
            'dashboard',
            'accounts:owner_dashboard',
            'accounts:customer_dashboard',
            'accounts:profile',
            'products:index',
            'shop:index',
        ]:
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse('accounts:index'), resp.url)

        # Register & sign in as Customer
        self.client.post(reverse('accounts:customer_register'), data=self.customer_data)
        self.assertEqual(self.client.get(reverse('accounts:customer_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:owner_dashboard')).status_code, 403)
        self.assertEqual(self.client.get(reverse('shop:index')).status_code, 403)
        self.assertEqual(self.client.get(reverse('employees:index')).status_code, 403)
        self.assertEqual(self.client.get(reverse('customers:index')).status_code, 403)
        self.assertEqual(self.client.get(reverse('products:index')).status_code, 403)
        self.assertEqual(self.client.get(reverse('sales:index')).status_code, 403)
        self.assertEqual(self.client.get(reverse('invoices:index')).status_code, 403)

        # Logout clears session
        logout_resp = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(logout_resp, reverse('accounts:index'))
        self.assertEqual(
            self.client.get(reverse('accounts:customer_dashboard')).status_code,
            302,
        )

        # Register & sign in as Owner -> blocked from customer dashboard
        self.client.post(reverse('accounts:owner_register'), data=self.owner_data)
        self.assertEqual(self.client.get(reverse('accounts:owner_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('shop:index')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:customer_dashboard')).status_code, 403)
