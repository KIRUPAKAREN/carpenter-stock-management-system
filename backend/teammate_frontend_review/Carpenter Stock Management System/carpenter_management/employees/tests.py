from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import OwnerProfile, UserProfile

User = get_user_model()


class EmployeeDirectoryUiTests(TestCase):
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

    def test_employee_directory_renders_search_and_unavailable_save_state(self):
        response = self.client.get(reverse('employees:index'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Search employees')
        self.assertContains(response, 'Add Employee')
        self.assertContains(response, 'employeeFormModal')
        self.assertContains(response, 'employeeDetailsModal')
        self.assertContains(response, 'Save unavailable')
        self.assertContains(response, 'No employee records are available')
