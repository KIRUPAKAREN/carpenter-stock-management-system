from django.core.validators import RegexValidator

phone_validator = RegexValidator(
    regex=r'^\+?[0-9\-\s]{7,20}$',
    message='Enter a valid phone number (7 to 20 digits, optional +, spaces, or hyphens).',
)
