import re

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from .models import (
    CustomerProfile,
    OwnerProfile,
    UserProfile,
    gst_validator,
    phone_validator,
)

User = get_user_model()


class BootstrapFormMixin:
    """Apply Bootstrap 5 styling and invalid classes cleanly to all fields."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get('class', '')
            if 'form-control' not in existing:
                field.widget.attrs['class'] = f'{existing} form-control'.strip()

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                existing = self.fields[name].widget.attrs.get('class', '')
                if 'is-invalid' not in existing:
                    self.fields[name].widget.attrs['class'] = f'{existing} is-invalid'.strip()


class ShopSettingsForm(BootstrapFormMixin, forms.Form):
    """Edit shop and owner contact details using the existing profile records."""

    shop_name = forms.CharField(label='Shop Name', max_length=200)
    owner_name = forms.CharField(label='Owner Name', max_length=150)
    phone_number = forms.CharField(
        label='Contact Number',
        max_length=16,
        widget=forms.TextInput(attrs={'autocomplete': 'tel', 'inputmode': 'tel'}),
    )
    shop_address = forms.CharField(
        label='Shop Address',
        max_length=500,
        widget=forms.Textarea(attrs={'rows': 3}),
    )
    gst_number = forms.CharField(
        label='GST Number',
        max_length=15,
        widget=forms.TextInput(attrs={'style': 'text-transform: uppercase;'}),
    )

    def __init__(self, owner_profile, user_profile, *args, **kwargs):
        self.owner_profile = owner_profile
        self.user_profile = user_profile
        kwargs.setdefault(
            'initial',
            {
                'shop_name': owner_profile.shop_name,
                'owner_name': user_profile.full_name,
                'phone_number': user_profile.phone_number,
                'shop_address': owner_profile.shop_address,
                'gst_number': owner_profile.gst_number,
            },
        )
        super().__init__(*args, **kwargs)

    def clean_shop_name(self):
        return self.cleaned_data['shop_name'].strip()

    def clean_owner_name(self):
        return self.cleaned_data['owner_name'].strip()

    def clean_shop_address(self):
        return self.cleaned_data['shop_address'].strip()

    def clean_phone_number(self):
        phone_number = re.sub(r'[\s\-()]', '', self.cleaned_data['phone_number'])
        phone_validator(phone_number)
        if UserProfile.objects.filter(phone_number=phone_number).exclude(
            pk=self.user_profile.pk
        ).exists():
            raise ValidationError('An account with this phone number already exists.')
        return phone_number

    def clean_gst_number(self):
        gst_number = self.cleaned_data['gst_number'].strip().upper()
        gst_validator(gst_number)
        if OwnerProfile.objects.filter(gst_number=gst_number).exclude(
            pk=self.owner_profile.pk
        ).exists():
            raise ValidationError('This GST number is already registered with another shop.')
        return gst_number

    def save(self):
        with transaction.atomic():
            self.owner_profile.shop_name = self.cleaned_data['shop_name']
            self.owner_profile.shop_address = self.cleaned_data['shop_address']
            self.owner_profile.gst_number = self.cleaned_data['gst_number']
            self.owner_profile.save(
                update_fields=['shop_name', 'shop_address', 'gst_number', 'updated_at']
            )

            self.user_profile.full_name = self.cleaned_data['owner_name']
            self.user_profile.phone_number = self.cleaned_data['phone_number']
            self.user_profile.save(update_fields=['full_name', 'phone_number', 'updated_at'])

            user = self.user_profile.user
            user.first_name = self.cleaned_data['owner_name']
            user.save(update_fields=['first_name'])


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
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
            raise ValidationError('An account with this email address already exists.')
        return email

    def clean_phone_number(self):
        raw_phone = self.cleaned_data['phone_number']
        normalized = re.sub(r'[\s\-()]', '', raw_phone)
        phone_validator(normalized)
        if UserProfile.objects.filter(phone_number=normalized).exists():
            raise ValidationError('An account with this phone number already exists.')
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
            temp_user = User(
                username=email,
                email=email,
                first_name=self._get_display_name(),
            )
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
        max_length=200,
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
        if OwnerProfile.objects.filter(gst_number=gst).exists():
            raise ValidationError('This GST number is already registered with another shop.')
        return gst

    def save(self):
        with transaction.atomic():
            email = self.cleaned_data['email']
            owner_name = self.cleaned_data['owner_name']
            user = User.objects.create_user(
                username=email,
                email=email,
                password=self.cleaned_data['password'],
                first_name=owner_name[:150],
            )
            UserProfile.objects.create(
                user=user,
                role=UserProfile.ROLE_OWNER,
                full_name=owner_name,
                phone_number=self.cleaned_data['phone_number'],
            )
            OwnerProfile.objects.create(
                user=user,
                shop_name=self.cleaned_data['shop_name'],
                shop_address=self.cleaned_data['shop_address'],
                gst_number=self.cleaned_data['gst_number'],
            )
        return user


class CustomerRegistrationForm(BaseRegistrationForm):
    """Registration form for workshop customers."""

    customer_name = forms.CharField(
        label='Customer Name',
        min_length=2,
        max_length=150,
        widget=forms.TextInput(attrs={'placeholder': 'Your full name'}),
    )

    field_order = [
        'customer_name',
        'email',
        'phone_number',
        'password',
        'confirm_password',
    ]

    def clean_customer_name(self):
        return self.cleaned_data['customer_name'].strip()

    def save(self):
        with transaction.atomic():
            email = self.cleaned_data['email']
            customer_name = self.cleaned_data['customer_name']
            user = User.objects.create_user(
                username=email,
                email=email,
                password=self.cleaned_data['password'],
                first_name=customer_name[:150],
            )
            UserProfile.objects.create(
                user=user,
                role=UserProfile.ROLE_CUSTOMER,
                full_name=customer_name,
                phone_number=self.cleaned_data['phone_number'],
            )
            CustomerProfile.objects.create(user=user)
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
        email = (cleaned_data.get('email') or '').strip().lower()
        password = cleaned_data.get('password')

        if email and password:
            user = authenticate(self.request, username=email, password=password)
            if user is None:
                raise ValidationError('Invalid email address or password.')

            profile = getattr(user, 'profile', None)
            if profile is None:
                raise ValidationError(
                    'This account does not have an assigned Owner or Customer profile.'
                )

            if profile.role != self.expected_role:
                if profile.role == UserProfile.ROLE_CUSTOMER:
                    raise ValidationError(
                        'This account is registered as a Customer. Please sign in on the Customer Login page.'
                    )
                if profile.role == UserProfile.ROLE_OWNER:
                    raise ValidationError(
                        'This account is registered as a Shop Owner. Please sign in on the Owner Login page.'
                    )
                raise ValidationError('This account cannot access this login portal.')

            self.user_cache = user
        return cleaned_data

    def get_user(self):
        return self.user_cache
