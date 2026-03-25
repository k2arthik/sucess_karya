import os
import django
from django.db import connection

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'myproject.settings')
django.setup()

with connection.cursor() as cursor:
    try:
        # Check current columns
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'core_blog'")
        columns = [row[0] for row in cursor.fetchall()]
        print(f"Initial columns in core_blog: {columns}")

        if 'image' not in columns:
            print("Adding image column...")
            cursor.execute("ALTER TABLE core_blog ADD COLUMN image character varying(100) DEFAULT ''")
        
        if 'category' not in columns:
            print("Adding category column...")
            cursor.execute("ALTER TABLE core_blog ADD COLUMN category character varying(100) DEFAULT 'Spiritual'")
            
        if 'excerpt' not in columns:
            print("Adding excerpt column...")
            cursor.execute("ALTER TABLE core_blog ADD COLUMN excerpt text DEFAULT ''")
            
        if 'content' not in columns:
            print("Adding content column...")
            cursor.execute("ALTER TABLE core_blog ADD COLUMN content text DEFAULT ''")

        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'core_blog'")
        new_columns = [row[0] for row in cursor.fetchall()]
        print(f"Final columns in core_blog: {new_columns}")

    except Exception as e:
        print(f"Error during core_blog schema fix: {e}")
