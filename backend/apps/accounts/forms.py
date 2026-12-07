import re
import uuid
from decimal import Decimal

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import transaction
from django.utils.text import slugify

from apps.core.validators import phone_validator
from apps.customers.models import Customer
from apps.shops.models import Shop

User = get_user_model()

gst_validator = RegexValidator(
    regex=r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$',
    message='Enter a valid 15-character GST number (e.g., 27ABCDE1234F1Z5).',
)


def _generate_unique_shop_code(shop_name):
    base = slugify(shop_name)[:40] or 'shop'
    candidate = base
    while Shop.objects.filter(code=candidate).exists():
        candidate = f'{base[:33]}-{uuid.uuid4().hex[:6]}'
    return candidate


class BootstrapFormMixin:
    """Apply Bootstrap 5 styling and invalid classes cleanly to all fields."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get('class', '')
            if isinstance(field.widget, forms.Select):
                css_class = 'form-select'
            else:
                css_class = 'form-control'
            if css_class not in existing:
                field.widget.attrs['class'] = f'{existing} {css_class}'.strip()

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                existing = self.fields[name].widget.attrs.get('class', '')
                if 'is-invalid' not in existing:
                    self.fields[name].widget.attrs['class'] = f'{existing} is-invalid'.strip()


class ShopSettingsForm(BootstrapFormMixin, forms.Form):
    """Edit shop profile, GST/discount defaults, and owner contact details."""

    shop_name = forms.CharField(label='Shop Name', max_length=150)
    owner_name = forms.CharField(label='Owner Name', max_length=150)
    phone_number = forms.CharField(
        label='Contact Number',
        max_length=20,
        widget=forms.TextInput(attrs={'autocomplete': 'tel', 'inputmode': 'tel'}),
    )
    email = forms.EmailField(label='Shop Email', required=False)
    gst_number = forms.CharField(
        label='GST Number',
        max_length=15,
        required=False,
        widget=forms.TextInput(attrs={'style': 'text-transform: uppercase;'}),
    )
    gst_percentage = forms.DecimalField(
        label='Default GST (%)',
        min_value=Decimal('0'),
        max_value=Decimal('100'),
        decimal_places=2,
    )
    default_discount_percentage = forms.DecimalField(
        label='Default Discount (%)',
        min_value=Decimal('0'),
        max_value=Decimal('100'),
        decimal_places=2,
    )
    storage_capacity = forms.DecimalField(
        label='Storage Capacity',
        min_value=Decimal('1'),
        decimal_places=2,
        required=False,
    )
    capacity_measurement_method = forms.ChoiceField(
        label='Capacity Measurement Method',
        choices=Shop.CapacityMethod.choices,
        required=False,
    )
    city = forms.CharField(label='City', max_length=100, required=False)
    shop_address = forms.CharField(
        label='Shop Address',
        max_length=500,
        widget=forms.Textarea(attrs={'rows': 3}),
    )

    def __init__(self, shop, user, *args, **kwargs):
        self.shop = shop
        self.user = user
        kwargs.setdefault(
            'initial',
            {
                'shop_name': shop.name,
                'owner_name': shop.owner_name or user.full_name,
                'phone_number': shop.phone or user.phone,
                'email': shop.email or user.email,
                'gst_number': shop.gst_number,
                'gst_percentage': shop.gst_percentage,
                'default_discount_percentage': shop.default_discount_percentage,
                'storage_capacity': shop.storage_capacity,
                'capacity_measurement_method': shop.capacity_measurement_method,
                'city': shop.city,
                'shop_address': shop.address,
            },
        )
        super().__init__(*args, **kwargs)

    def clean_shop_name(self):
        return self.cleaned_data['shop_name'].strip()

    def clean_owner_name(self):
        return self.cleaned_data['owner_name'].strip()

    def clean_shop_address(self):
        return self.cleaned_data['shop_address'].strip()

    def clean_city(self):
        return self.cleaned_data.get('city', '').strip()

    def clean_phone_number(self):
        phone_number = re.sub(r'[\s\-()]', '', self.cleaned_data['phone_number'])
        phone_validator(phone_number)
        return phone_number

    def clean_gst_number(self):
        gst_number = self.cleaned_data.get('gst_number', '').strip().upper()
        if gst_number:
            gst_validator(gst_number)
            if Shop.objects.filter(gst_number=gst_number).exclude(pk=self.shop.pk).exists():
                raise ValidationError('This GST number is already registered with another shop.')
        return gst_number

    def save(self):
        with transaction.atomic():
            self.shop.name = self.cleaned_data['shop_name']
            self.shop.owner_name = self.cleaned_data['owner_name']
            self.shop.phone = self.cleaned_data['phone_number']
            self.shop.email = self.cleaned_data.get('email', '').strip()
            self.shop.address = self.cleaned_data['shop_address']
            self.shop.city = self.cleaned_data.get('city', '')
            self.shop.gst_number = self.cleaned_data['gst_number']
            self.shop.gst_percentage = self.cleaned_data['gst_percentage']
            self.shop.default_discount_percentage = self.cleaned_data['default_discount_percentage']
            self.shop.storage_capacity = (
                self.cleaned_data.get('storage_capacity') or self.shop.storage_capacity
            )
            self.shop.capacity_measurement_method = (
                self.cleaned_data.get('capacity_measurement_method')
                or self.shop.capacity_measurement_method
            )
            self.shop.save()

            self.user.full_name = self.cleaned_data['owner_name']
            self.user.phone = self.cleaned_data['phone_number']
            self.user.save(update_fields=['full_name', 'phone', 'updated_at'])
        return self.shop


class BaseRegistrationForm(BootstrapFormMixin, forms.Form):
    """Shared validation for email, phone number, and password confirmation."""

    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(
            attrs={'placeholder': 'you@example.com', 'autocomplete': 'email'}
        ),
    )
    phone_number = forms.CharField(
        label='Phone Number',
        max_length=20,
        help_text='10 to 15 digits (optional + country code).',
        widget=forms.TextInput(
            attrs={'placeholder': '+919876543210', 'autocomplete': 'tel'}
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(
            attrs={'placeholder': 'Create a strong password', 'autocomplete': 'new-password'}
        ),
    )
    confirm_password = forms.CharField(
        label='Confirm Password',
        widget=forms.PasswordInput(
            attrs={'placeholder': 'Re-enter your password', 'autocomplete': 'new-password'}
        ),
    )

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data['email'].strip())
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError('An account with this email address already exists.')
        return email

    def clean_phone_number(self):
        raw_phone = self.cleaned_data['phone_number']
        normalized = re.sub(r'[\s\-()]', '', raw_phone)
        phone_validator(normalized)
        return normalized

    def _get_display_name(self):
        return (
            self.cleaned_data.get('owner_name')
            or self.cleaned_data.get('customer_name')
            or ''
        )

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        email = cleaned_data.get('email', '')

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', 'Passwords do not match.')
        elif password:
            temp_user = User(email=email, full_name=self._get_display_name() or 'User')
            try:
                validate_password(password, user=temp_user)
            except ValidationError as exc:
                self.add_error('password', exc)
        return cleaned_data


class OwnerRegistrationForm(BaseRegistrationForm):
    """Registration form for carpenter shop owners."""

    owner_name = forms.CharField(
        label='Owner Name',
        min_length=2,
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Full name of the shop owner'}),
    )
    shop_name = forms.CharField(
        label='Shop Name',
        min_length=2,
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'e.g. Sharma Timber & Woodworks'}),
    )
    gst_number = forms.CharField(
        label='GST Number',
        max_length=15,
        help_text='15-character GSTIN (e.g. 27ABCDE1234F1Z5).',
        widget=forms.TextInput(
            attrs={'placeholder': '27ABCDE1234F1Z5', 'style': 'text-transform: uppercase;'}
        ),
    )
    shop_address = forms.CharField(
        label='Shop Address',
        min_length=5,
        max_length=500,
        widget=forms.Textarea(
            attrs={
                'rows': 3,
                'placeholder': 'Shop street address, area, city, and PIN code',
            }
        ),
    )

    field_order = [
        'owner_name',
        'shop_name',
        'email',
        'phone_number',
        'gst_number',
        'shop_address',
        'password',
        'confirm_password',
    ]

    def clean_shop_name(self):
        return self.cleaned_data['shop_name'].strip()

    def clean_owner_name(self):
        return self.cleaned_data['owner_name'].strip()

    def clean_shop_address(self):
        return self.cleaned_data['shop_address'].strip()

    def clean_gst_number(self):
        gst = self.cleaned_data['gst_number'].strip().upper()
        gst_validator(gst)
        if Shop.objects.filter(gst_number=gst).exists():
            raise ValidationError('This GST number is already registered with another shop.')
        return gst

    def save(self):
        with transaction.atomic():
            email = self.cleaned_data['email']
            owner_name = self.cleaned_data['owner_name']
            shop_name = self.cleaned_data['shop_name']
            shop = Shop.objects.create(
                name=shop_name,
                code=_generate_unique_shop_code(shop_name),
                owner_name=owner_name,
                phone=self.cleaned_data['phone_number'],
                email=email,
                address=self.cleaned_data['shop_address'],
                gst_number=self.cleaned_data['gst_number'],
            )
            user = User.objects.create_user(
                email=email,
                full_name=owner_name,
                phone=self.cleaned_data['phone_number'],
                password=self.cleaned_data['password'],
                shop=shop,
                role=User.Role.SHOP_OWNER,
            )
        return user


class CustomerRegistrationForm(BaseRegistrationForm):
    """Registration form for workshop customers linked to a registered shop."""

    shop = forms.ModelChoiceField(
        label='Carpenter Shop',
        queryset=Shop.objects.filter(is_active=True).order_by('name'),
        empty_label='Select your carpenter shop',
    )
    customer_name = forms.CharField(
        label='Customer Name',
        min_length=2,
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Your full name'}),
    )

    field_order = [
        'shop',
        'customer_name',
        'email',
        'phone_number',
        'password',
        'confirm_password',
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        active_shops = Shop.objects.filter(is_active=True).order_by('name')
        self.fields['shop'].queryset = active_shops
        if active_shops.count() == 1 and not self.is_bound:
            self.fields['shop'].initial = active_shops.first()

    def clean_customer_name(self):
        return self.cleaned_data['customer_name'].strip()

    def clean(self):
        cleaned_data = super().clean()
        shop = cleaned_data.get('shop')
        phone = cleaned_data.get('phone_number')
        if shop and phone:
            existing_customer = Customer.objects.for_shop(shop).filter(phone=phone).first()
            if existing_customer and existing_customer.user_id is not None:
                self.add_error(
                    'phone_number',
                    'A customer portal account with this phone number already exists for this shop.',
                )
        return cleaned_data

    def save(self):
        with transaction.atomic():
            shop = self.cleaned_data['shop']
            email = self.cleaned_data['email']
            customer_name = self.cleaned_data['customer_name']
            phone = self.cleaned_data['phone_number']

            user = User.objects.create_user(
                email=email,
                full_name=customer_name,
                phone=phone,
                password=self.cleaned_data['password'],
                shop=shop,
                role=User.Role.CUSTOMER,
            )
            existing = Customer.objects.for_shop(shop).filter(phone=phone, user__isnull=True).first()
            if existing:
                existing.user = user
                existing.name = customer_name
                if not existing.email:
                    existing.email = email
                existing.save(update_fields=['user', 'name', 'email', 'updated_at'])
            else:
                Customer.objects.create(
                    shop=shop,
                    user=user,
                    name=customer_name,
                    phone=phone,
                    email=email,
                )
        return user


class RoleLoginForm(BootstrapFormMixin, forms.Form):
    """Email + password login form restricted to a specific user role."""

    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(
            attrs={'placeholder': 'you@example.com', 'autocomplete': 'email'}
        ),
    )
    password = forms.CharField(
        label='Password',
        widget=forms.PasswordInput(
            attrs={'placeholder': 'Enter your password', 'autocomplete': 'current-password'}
        ),
    )

    def __init__(self, expected_role, request=None, *args, **kwargs):
        self.expected_role = expected_role
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        email = User.objects.normalize_email((cleaned_data.get('email') or '').strip())
        password = cleaned_data.get('password')

        if email and password:
            user = authenticate(self.request, username=email, password=password)
            if user is None:
                raise ValidationError('Invalid email address or password.')

            if user.role != self.expected_role:
                if user.role == User.Role.CUSTOMER:
                    raise ValidationError(
                        'This account is registered as a Customer. Please sign in on the Customer Login page.'
                    )
                if user.role == User.Role.SHOP_OWNER:
                    raise ValidationError(
                        'This account is registered as a Shop Owner. Please sign in on the Owner Login page.'
                    )
                raise ValidationError('This account cannot access this login portal.')

            if not user.shop_id or not user.shop.is_active:
                raise ValidationError('Your assigned shop is inactive or missing.')

            self.user_cache = user
        return cleaned_data

    def get_user(self):
        return self.user_cache
