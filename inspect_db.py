import os
import django
from django.db import connection

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django.setup()

with connection.cursor() as cursor:
    try:
        cursor.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'core_photo'")
        columns = cursor.fetchall()
        print("Columns in core_photo:")
        for col in columns:
            print(f"  {col[0]}: {col[1]}")
    except Exception as e:
        print(f"Error: {e}")
