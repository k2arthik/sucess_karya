import os
import django
from django.db import connection

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django.setup()

with connection.cursor() as cursor:
    try:
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'core_video'")
        columns = [row[0] for row in cursor.fetchall()]
        print(f"Columns in core_video: {columns}")
    except Exception as e:
        print(f"Error: {e}")
