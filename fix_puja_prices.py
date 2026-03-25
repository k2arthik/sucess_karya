import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django.setup()

from core.models import Puja
import re

def clean_price(price_str):
    if not price_str:
        return "0"
    # Extract only numbers and decimals
    numeric_part = re.sub(r'[^0-9.]', '', price_str)
    if not numeric_part:
        return "0"
    return numeric_part

pujas = Puja.objects.all()
for puja in pujas:
    print(f"Puja: {puja.title}, Price: '{puja.price}'")
    cleaned = clean_price(puja.price)
    if cleaned != puja.price:
        print(f"  -> Cleaning to: {cleaned}")
        puja.price = cleaned
        puja.save()

print("Done cleaning Puja prices.")
