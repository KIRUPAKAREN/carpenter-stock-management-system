from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.shops.models import Shop

User = get_user_model()


class AuthenticationAndRBACTests(APITestCase):
    """Tests registration, login, logout, role permissions, and cross-shop user isolation."""

    def setUp(self):
        self.shop_a = Shop.objects.create(
            name='Oak & Chisel',
            code='oak-chisel',
            owner_name='Ravi',
            phone='9876543210',
        )
        self.shop_b = Shop.objects.create(
            name='Teak Craft',
            code='teak-craft',
            owner_name='Suresh',
            phone='9876543211',
        )
        self.owner_a = User.objects.create_user(
            email='owner_a@oak.com',
            full_name='Ravi Owner',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.SHOP_OWNER,
        )
        self.manager_a = User.objects.create_user(
            email='manager_a@oak.com',
            full_name='Kiran Manager',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.MANAGER,
        )
        self.staff_a = User.objects.create_user(
            email='staff_a@oak.com',
            full_name='Mani Staff',
            password='Password@123',
            shop=self.shop_a,
            role=User.Role.STAFF,
        )
        self.owner_b = User.objects.create_user(
            email='owner_b@teak.com',
            full_name='Suresh Owner',
            password='Password@123',
            shop=self.shop_b,
            role=User.Role.SHOP_OWNER,
        )

    def test_unauthenticated_requests_are_rejected(self):
        self.assertEqual(
            self.client.get(reverse('accounts:me')).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(reverse('accounts:shop-user-list-create')).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(reverse('accounts:logout-api')).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_register_shop_and_owner_then_login_and_logout(self):
        register_url = reverse('accounts:register')
        response = self.client.post(
            register_url,
            {
                'shop_name': 'Pine Works',
                'shop_code': 'pine-works',
                'shop_phone': '9123456780',
                'shop_city': 'Madurai',
                'email': 'newowner@pineworks.com',
                'full_name': 'Karthik',
                'password': 'StrongPassword!99',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['user']['role'], User.Role.SHOP_OWNER)
        self.assertEqual(response.data['user']['shop']['code'], 'pine-works')

        # Wrong password rejected
        bad_login = self.client.post(
            reverse('accounts:login'),
            {'email': 'newowner@pineworks.com', 'password': 'WrongPassword'},
            format='json',
        )
        self.assertEqual(bad_login.status_code, status.HTTP_400_BAD_REQUEST)

        # Correct password succeeds and /me/ works
        good_login = self.client.post(
            reverse('accounts:login'),
            {'email': 'newowner@pineworks.com', 'password': 'StrongPassword!99'},
            format='json',
        )
        self.assertEqual(good_login.status_code, status.HTTP_200_OK)

        me_res = self.client.get(reverse('accounts:me'))
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)
        self.assertEqual(me_res.data['email'], 'newowner@pineworks.com')

        # Logout clears session and /me/ is rejected afterward
        logout_res = self.client.post(reverse('accounts:logout-api'))
        self.assertEqual(logout_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.get(reverse('accounts:me')).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_rbac_only_shop_owner_can_manage_shop_users(self):
        users_url = reverse('accounts:shop-user-list-create')

        # Staff cannot list or create users
        self.client.force_authenticate(user=self.staff_a)
        self.assertEqual(self.client.get(users_url).status_code, status.HTTP_403_FORBIDDEN)

        # Manager cannot manage user accounts
        self.client.force_authenticate(user=self.manager_a)
        self.assertEqual(self.client.get(users_url).status_code, status.HTTP_403_FORBIDDEN)

        # Shop Owner can list and create staff in their own shop (supplied shop id is ignored)
        self.client.force_authenticate(user=self.owner_a)
        create_res = self.client.post(
            users_url,
            {
                'email': 'carpenter2@oak.com',
                'full_name': 'Velu Carpenter',
                'phone': '9988776655',
                'role': User.Role.STAFF,
                'password': 'StrongPassword!99',
                'shop': self.shop_b.id,
            },
            format='json',
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        created_user = User.objects.get(email='carpenter2@oak.com')
        self.assertEqual(created_user.shop_id, self.shop_a.id)

        # Shop Owner A cannot see Shop B's owner/users
        list_res = self.client.get(users_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        returned_emails = {item['email'] for item in list_res.data['results']}
        self.assertIn('owner_a@oak.com', returned_emails)
        self.assertNotIn('owner_b@teak.com', returned_emails)

        # Shop Owner A cannot retrieve or edit Shop B's user by PK
        detail_b_url = reverse('accounts:shop-user-detail', kwargs={'pk': self.owner_b.pk})
        self.assertEqual(self.client.get(detail_b_url).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.patch(detail_b_url, {'full_name': 'Hacked'}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )
