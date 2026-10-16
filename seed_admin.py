"""
seed_admin.py — create a login from the command line (use it for the very first
ADMIN; after that, add users from the app's Admin → Users tab).

    python seed_admin.py                      # asks for username / role / password
    python seed_admin.py nawaz ADMIN
    python seed_admin.py md MANAGEMENT
Needs SUPABASE_URL / SUPABASE_KEY in .streamlit/secrets.toml (or environment).
"""
import getpass
import sys

import config
from auth import database as db
from auth.auth_manager import hash_password, MIN_PASSWORD_LEN


def main():
    if not db.configured():
        sys.exit("SUPABASE_URL / SUPABASE_KEY are not set (.streamlit/secrets.toml).")
    username = sys.argv[1] if len(sys.argv) > 1 else input("Username: ").strip()
    role = (sys.argv[2] if len(sys.argv) > 2 else input(f"Role {config.ROLES} [ADMIN]: ").strip() or "ADMIN").upper()
    if role not in config.ROLES:
        sys.exit(f"Role must be one of {config.ROLES}")
    pw = getpass.getpass(f"Password for {username} (min {MIN_PASSWORD_LEN} chars): ")
    if len(pw) < MIN_PASSWORD_LEN:
        sys.exit("Password too short.")
    if db.get_user(username):
        sys.exit("That username already exists.")
    db.create_user(username, hash_password(pw), role)
    print(f"Created {role} user '{username.lower()}'.")


if __name__ == "__main__":
    main()
