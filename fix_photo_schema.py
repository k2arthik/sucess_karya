import os
import django
from django.db import connection

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django.setup()

with connection.cursor() as cursor:
    try:
        # Check current columns
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'core_photo'")
        columns = [row[0] for row in cursor.fetchall()]
        print(f"Initial columns in core_photo: {columns}")

        if 'uploaded_at' in columns and 'created_at' not in columns:
            print("Renaming uploaded_at to created_at...")
            cursor.execute("ALTER TABLE core_photo RENAME COLUMN uploaded_at TO created_at")
        
        if 'description' in columns:
            print("Removing description column (not in model)...")
            cursor.execute("ALTER TABLE core_photo DROP COLUMN description")

        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'core_photo'")
        new_columns = [row[0] for row in cursor.fetchall()]
        print(f"Final columns in core_photo: {new_columns}")

    except Exception as e:
        print(f"Error during schema fix: {e}")
