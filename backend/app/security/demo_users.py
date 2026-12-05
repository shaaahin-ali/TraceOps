"""
Pre-seeded demo users for testing and demonstrations.
Allows full interactive access even if the database is offline.
"""

from app.models import UserRole

DEMO_USERS = {
    "sre@roottrace.dev": {
        "id": "user-sre-001",
        "name": "Alex Vance (SRE Lead)",
        "email": "sre@roottrace.dev",
        "role": UserRole.SRE,
        "password": "sre123",
    },
    "dev@roottrace.dev": {
        "id": "user-dev-001",
        "name": "Sam Taylor (Software Engineer)",
        "email": "dev@roottrace.dev",
        "role": UserRole.USER,
        "password": "dev123",
    },
    "admin@roottrace.dev": {
        "id": "user-admin-001",
        "name": "Morgan Reed (Incident Commander)",
        "email": "admin@roottrace.dev",
        "role": UserRole.ADMIN,
        "password": "admin123",
    },
}

