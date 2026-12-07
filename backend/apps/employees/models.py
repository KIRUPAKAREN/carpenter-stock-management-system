from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.core.models import ShopOwnedModel
from apps.core.validators import phone_validator


class Employee(ShopOwnedModel):
    """Represents a carpenter or staff member employed by a specific shop."""

    class Designation(models.TextChoices):
        CARPENTER = 'carpenter', 'Carpenter'
        HELPER = 'helper', 'Helper / Apprentice'
        MANAGER = 'manager', 'Workshop Manager'
        ACCOUNTANT = 'accountant', 'Accountant'
        SALES = 'sales', 'Sales Executive'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='employee_profile',
        help_text='Optional login account if this employee uses the system.',
    )
    employee_code = models.CharField(max_length=30)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, validators=[phone_validator])
    email = models.EmailField(blank=True)
    designation = models.CharField(
        max_length=30,
        choices=Designation.choices,
        default=Designation.CARPENTER,
    )
    job_role = models.CharField(max_length=100, blank=True)
    daily_wage = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    monthly_salary = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    joining_date = models.DateField()
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['full_name']
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'employee_code'],
                name='unique_employee_code_per_shop',
            ),
            models.UniqueConstraint(
                fields=['shop', 'phone'],
                condition=~Q(phone=''),
                name='unique_employee_phone_per_shop',
            ),
            models.CheckConstraint(
                condition=Q(daily_wage__gte=0) & Q(monthly_salary__gte=0),
                name='employee_non_negative_pay',
            ),
        ]

    def _validate_shop_consistency(self):
        if self.user_id and self.shop_id and self.user.shop_id != self.shop_id:
            raise ValidationError(
                {'user': 'Linked user account must belong to the same shop as the employee.'}
            )

    @property
    def name(self):
        return self.full_name

    @property
    def role(self):
        return self.job_role or self.get_designation_display()

    @property
    def phone_number(self):
        return self.phone

    @property
    def job_title(self):
        return self.role

    def clean(self):
        super().clean()
        self._validate_shop_consistency()

    def save(self, *args, **kwargs):
        self._validate_shop_consistency()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.full_name} ({self.employee_code})'
