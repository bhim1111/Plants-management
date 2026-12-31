from django.conf import settings


def nursery(request):
    return {
        "nursery_name": settings.NURSERY_NAME,
        "nursery_tagline": settings.NURSERY_TAGLINE,
        "currency": settings.NURSERY_CURRENCY,
        "nursery_phone": settings.NURSERY_PHONE,
        "nursery_address": settings.NURSERY_ADDRESS,
        "demo_password": settings.DEMO_PASSWORD,
    }
