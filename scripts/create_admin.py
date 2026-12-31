"""Interactively create the first administrator for the local app database."""

import argparse
import getpass
import re
from uuid import uuid4

from pwdlib import PasswordHash
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import application_engine

PASSWORD_HASH = PasswordHash.recommended()


def reset_admin_password(db: Session, username: str, password: str) -> str:
    if len(password) < 14:
        raise ValueError("Password must be at least 14 characters.")
    user_id = db.execute(
        text(
            """SELECT id FROM admin_users
            WHERE username=:username AND role='admin' AND active=true FOR UPDATE"""
        ),
        {"username": username},
    ).scalar_one_or_none()
    if user_id is None:
        raise LookupError("No active administrator matches that username.")
    db.execute(
        text("UPDATE admin_users SET password_hash=:hash WHERE id=:id"),
        {"hash": PASSWORD_HASH.hash(password), "id": user_id},
    )
    db.execute(text("DELETE FROM admin_sessions WHERE user_id=:id"), {"id": user_id})
    db.execute(
        text(
            """INSERT INTO admin_audit_log
            (id,user_id,action,resource_type,resource_id,created_at)
            VALUES (:id,:user,'local_administrator_password_recovered',
            'admin_user',:resource,now())"""
        ),
        {"id": str(uuid4()), "user": user_id, "resource": user_id},
    )
    return user_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=("admin", "operator"), default="admin")
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Interactively reset an existing active administrator password",
    )
    args = parser.parse_args()
    if args.reset_password and args.role != "admin":
        parser.error("--reset-password cannot be combined with --role")
    role = args.role

    engine = application_engine(settings())
    try:
        if args.reset_password:
            with Session(engine) as db:
                usernames = (
                    db.execute(
                        text(
                            """SELECT username FROM admin_users
                        WHERE role='admin' AND active=true ORDER BY username"""
                        )
                    )
                    .scalars()
                    .all()
                )
            if not usernames:
                raise SystemExit("No active administrator accounts were found.")
            print("Active administrator usernames: " + ", ".join(usernames))
            username = input("Administrator username to recover: ").strip()
            if username not in usernames:
                raise SystemExit("Choose an active administrator username shown above.")
            password = getpass.getpass(
                "New administrator password (minimum 14 characters): "
            )
            confirmation = getpass.getpass("Confirm new password: ")
            if len(password) < 14 or password != confirmation:
                raise SystemExit(
                    "Password confirmation failed or password is too short."
                )
            with Session(engine) as db:
                reset_admin_password(db, username, password)
                db.commit()
            print("Administrator password reset; existing sessions were revoked.")
            return

        username = input("Administrator username: ").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,100}", username):
            raise SystemExit("Use 3-100 letters, digits, dots, underscores or hyphens.")
        password = getpass.getpass("Administrator password (minimum 14 characters): ")
        confirmation = getpass.getpass("Confirm password: ")
        if len(password) < 14 or password != confirmation:
            raise SystemExit("Password confirmation failed or password is too short.")
        with Session(engine) as db:
            has_admin = db.scalar(
                text("SELECT EXISTS (SELECT 1 FROM admin_users WHERE role='admin')")
            )
            if has_admin and role == "admin":
                print(
                    "An administrator already exists; use --reset-password to recover one, "
                    "or create an operator with --role operator."
                )
                raise SystemExit(2)
            if not has_admin and role != "admin":
                raise SystemExit("Create the initial administrator before operators.")
            user_id = str(uuid4())
            db.execute(
                text(
                    """INSERT INTO admin_users
                    (id,username,password_hash,role,active,created_at)
                    VALUES (:id,:username,:hash,:role,true,now())"""
                ),
                {
                    "id": user_id,
                    "username": username,
                    "hash": PASSWORD_HASH.hash(password),
                    "role": role,
                },
            )
            db.execute(
                text(
                    """INSERT INTO admin_audit_log
                    (id,user_id,action,resource_type,resource_id,created_at)
                    VALUES (:id,:user,'account_provisioned','admin_user',:resource,now())"""
                ),
                {"id": str(uuid4()), "user": user_id, "resource": user_id},
            )
            db.commit()
    finally:
        engine.dispose()
    print("Administrator created. Sign in at http://127.0.0.1:4200.")


if __name__ == "__main__":
    main()
