"""User Repository - Data access layer for user operations.

This module handles all database operations related to users,
including authentication and online-user tracking.
"""
from typing import Optional, Dict, Any, List
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

from core.base_repository import BaseRepository
from core.organization.ghost import ghost_exclude_clause
from database import dict_from_row


class UserRepository(BaseRepository):
    """Repository for user data access operations."""

    def get_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Get a user by ID with role information."""
        return self.query_one('''
            SELECT u.*, r.name as role_name, r.description as role_description,
                   r.can_add_invoices, r.can_edit_invoices, r.can_delete_invoices, r.can_view_invoices,
                   r.can_access_accounting, r.can_access_settings, r.can_access_connectors,
                   r.can_access_templates, r.can_access_hr, r.is_hr_manager,
                   r.can_access_crm, r.can_access_marketing,
                   r.can_edit_crm, r.can_delete_crm, r.can_export_crm,
                   r.can_view_original_punches, r.can_view_adjusted_punches,
                   r.can_adjust_punches,
                   r.can_access_carpark, r.can_edit_carpark, r.can_delete_carpark,
                   r.can_access_carpark_mobile, r.can_view_carpark_finance,
                   r.can_access_logistics,
                   r.can_request_delivery,
                   r.can_access_buyback,
                   c.id as company_id
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            LEFT JOIN companies c ON c.id = u.company_id
            WHERE u.id = %s
        ''', (user_id,))

    def get_by_cnp(self, cnp: str) -> Optional[Dict[str, Any]]:
        """Get a user by CNP."""
        return self.query_one(
            'SELECT id, name, email, company, cnp FROM users WHERE cnp = %s',
            (cnp,))

    def get_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        """Get a user by email address with role information."""
        return self.query_one('''
            SELECT u.*, r.name as role_name, r.description as role_description,
                   r.can_add_invoices, r.can_edit_invoices, r.can_delete_invoices, r.can_view_invoices,
                   r.can_access_accounting, r.can_access_settings, r.can_access_connectors,
                   r.can_access_templates, r.can_access_hr, r.is_hr_manager,
                   r.can_access_crm, r.can_access_marketing,
                   r.can_edit_crm, r.can_delete_crm, r.can_export_crm,
                   r.can_view_original_punches, r.can_view_adjusted_punches,
                   r.can_adjust_punches,
                   r.can_access_carpark, r.can_edit_carpark, r.can_delete_carpark,
                   r.can_access_carpark_mobile, r.can_view_carpark_finance,
                   r.can_access_logistics,
                   r.can_request_delivery,
                   r.can_access_buyback,
                   c.id as company_id
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            LEFT JOIN companies c ON c.id = u.company_id
            WHERE u.email = %s
        ''', (email,))

    def update_password(self, user_id: int, password: str) -> bool:
        """Update the password for a user."""
        password_hash = generate_password_hash(password)
        return self.execute('''
            UPDATE users SET password_hash = %s, updated_at = CURRENT_TIMESTAMP
            WHERE id = %s
        ''', (password_hash, user_id)) > 0

    def update_last_login(self, user_id: int) -> bool:
        """Update the last login timestamp for a user."""
        return self.execute('''
            UPDATE users SET last_login = CURRENT_TIMESTAMP
            WHERE id = %s
        ''', (user_id,)) > 0

    def update_last_seen(self, user_id: int) -> bool:
        """Update the last seen timestamp for a user."""
        return self.execute('''
            UPDATE users SET last_seen = CURRENT_TIMESTAMP
            WHERE id = %s
        ''', (user_id,)) > 0

    def set_ghost(self, user_id: int, is_ghost: bool) -> bool:
        """Set (or clear) the ghost flag for a user (leadership-privacy)."""
        self.execute('UPDATE users SET is_ghost = %s WHERE id = %s', (bool(is_ghost), user_id))
        return True

    def set_otp_exempt(self, user_id: int, otp_exempt: bool) -> bool:
        """Exempt (or re-enable) a specific user from OTP/2FA at login.

        When True the user signs in single-factor regardless of role (viewers
        are already single-factor). Security-sensitive — admin-gated at the
        route layer and audit-logged by the caller.
        """
        self.execute('UPDATE users SET otp_exempt = %s WHERE id = %s', (bool(otp_exempt), user_id))
        return True

    def get_online_users(self, minutes: int = 5) -> List[Dict[str, Any]]:
        """Get users who have been active in the last N minutes.

        Ghost exclusion uses the DEFAULT (request-context) viewer: this is a
        read/presence surface, so super-admins on the ghost-visible allowlist
        still see ghosts online, everyone else doesn't (leadership privacy).
        """
        gfrag, gargs = ghost_exclude_clause('id')
        rows = self.query_all(f'''
            SELECT id, name, email, last_seen
            FROM users
            WHERE last_seen IS NOT NULL
              AND last_seen > CURRENT_TIMESTAMP - INTERVAL '%s minutes'
              {gfrag}
            ORDER BY last_seen DESC
        ''', (minutes,) + tuple(gargs))
        return [{'id': row['id'], 'name': row['name'], 'email': row['email']} for row in rows]

    # --- Authentication Methods ---

    def authenticate(self, email: str, password: str) -> Optional[Dict[str, Any]]:
        """Authenticate user by email and password."""
        user = self.get_by_email(email)
        if not user or not user.get('is_active', False) or not user.get('password_hash'):
            return None
        if not check_password_hash(user['password_hash'], password):
            return None
        return user

    def get_by_phone(self, raw_phone: str) -> Optional[Dict[str, Any]]:
        """Get a single ACTIVE user by phone (any format) with role info.

        Normalizes the raw input through the same SQL function that backs
        users.phone_normalized, so storage and lookup can never diverge.
        Returns None if the number is invalid, matches nobody, or is
        ambiguous (>1 active account shares it).
        """
        rows = self.query_all('''
            SELECT u.*, r.name as role_name, r.description as role_description,
                   r.can_add_invoices, r.can_edit_invoices, r.can_delete_invoices, r.can_view_invoices,
                   r.can_access_accounting, r.can_access_settings, r.can_access_connectors,
                   r.can_access_templates, r.can_access_hr, r.is_hr_manager,
                   r.can_access_crm, r.can_access_marketing,
                   r.can_edit_crm, r.can_delete_crm, r.can_export_crm,
                   r.can_view_original_punches, r.can_view_adjusted_punches,
                   r.can_adjust_punches,
                   r.can_access_carpark, r.can_edit_carpark, r.can_delete_carpark,
                   r.can_access_carpark_mobile, r.can_view_carpark_finance,
                   r.can_access_logistics,
                   r.can_request_delivery,
                   r.can_access_buyback,
                   c.id as company_id
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            LEFT JOIN companies c ON c.id = u.company_id
            WHERE u.phone_normalized = fn_normalize_phone(%s)
              AND fn_normalize_phone(%s) IS NOT NULL
              AND u.is_active = TRUE
        ''', (raw_phone, raw_phone))
        if len(rows) != 1:
            return None
        return rows[0]

    def authenticate_identifier(self, identifier: str, password: str) -> Optional[Dict[str, Any]]:
        """Authenticate by email OR phone. '@' in the identifier selects the
        email path; otherwise it is treated as a phone number."""
        identifier = (identifier or '').strip()
        if not identifier:
            return None
        if '@' in identifier:
            user = self.get_by_email(identifier)
        else:
            user = self.get_by_phone(identifier)
        if not user or not user.get('is_active', False) or not user.get('password_hash'):
            return None
        if not check_password_hash(user['password_hash'], password):
            return None
        return user

    def classify_login_failure(self, identifier: str) -> str:
        """Best-effort reason for why authenticate_identifier() returned None.

        For AUDIT LOGGING ONLY — never surface to the client (would enable
        account enumeration). Runs only on the failure path, so the extra
        lookup is cheap. Mirrors the checks in authenticate_identifier().
        """
        identifier = (identifier or '').strip()
        if not identifier:
            return 'empty_identifier'
        try:
            user = self.get_by_email(identifier) if '@' in identifier else self.get_by_phone(identifier)
        except Exception:
            return 'unknown'
        if not user:
            return 'unknown_account'
        if not user.get('is_active', False):
            return 'inactive_account'
        if not user.get('password_hash'):
            return 'no_password'
        return 'bad_password'

    def get_online_count(self, minutes: int = 5) -> dict:
        """Get online users count with user list.

        Delegates to get_online_users(), whose SQL already excludes ghosts
        (see ghost_exclude_clause() there) — so this count is in-SQL
        filtered, not a post-filter of an already-fetched list.
        """
        users = self.get_online_users(minutes)
        return {'count': len(users), 'users': users}

    # --- Password Reset Token Methods ---

    def create_reset_token(self, user_id: int, token: str, expires_at: datetime) -> bool:
        """Create a password reset token for a user.

        Invalidates any existing unused tokens for the same user.
        """
        def _work(cursor):
            cursor.execute('''
                UPDATE password_reset_tokens
                SET used_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND used_at IS NULL
            ''', (user_id,))
            cursor.execute('''
                INSERT INTO password_reset_tokens (user_id, token, expires_at)
                VALUES (%s, %s, %s)
            ''', (user_id, token, expires_at))
            return True

        return self.execute_many(_work)

    def get_reset_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Get a valid (not expired, not used) password reset token."""
        return self.query_one('''
            SELECT t.id, t.user_id, t.token, t.expires_at, t.created_at,
                   u.email, u.name
            FROM password_reset_tokens t
            JOIN users u ON t.user_id = u.id
            WHERE t.token = %s
              AND t.used_at IS NULL
              AND t.expires_at > CURRENT_TIMESTAMP
              AND u.is_active = TRUE
        ''', (token,))

    def mark_token_used(self, token: str) -> bool:
        """Mark a reset token as used."""
        return self.execute('''
            UPDATE password_reset_tokens
            SET used_at = CURRENT_TIMESTAMP
            WHERE token = %s AND used_at IS NULL
        ''', (token,)) > 0

    def delete_expired_tokens(self) -> int:
        """Delete expired and used tokens (cleanup)."""
        return self.execute('''
            DELETE FROM password_reset_tokens
            WHERE used_at IS NOT NULL
               OR expires_at < CURRENT_TIMESTAMP
        ''')

    # --- OTP Methods ---

    def create_otp(self, user_id: int, code: str, expires_at: datetime) -> Optional[int]:
        """Create an OTP code for a user. Cleans up old OTPs first."""
        def _work(cursor):
            # Cleanup expired/used OTPs for this user
            cursor.execute('''
                DELETE FROM otp_codes
                WHERE user_id = %s AND (used_at IS NOT NULL OR expires_at < CURRENT_TIMESTAMP)
            ''', (user_id,))
            # Also invalidate any active unused OTPs
            cursor.execute('''
                UPDATE otp_codes SET used_at = CURRENT_TIMESTAMP
                WHERE user_id = %s AND used_at IS NULL
            ''', (user_id,))
            # Insert new OTP
            cursor.execute('''
                INSERT INTO otp_codes (user_id, code, expires_at)
                VALUES (%s, %s, %s)
                RETURNING id
            ''', (user_id, code, expires_at))
            row = cursor.fetchone()
            return row['id'] if row else None

        return self.execute_many(_work)

    def get_otp(self, otp_id: int) -> Optional[Dict[str, Any]]:
        """Get an OTP by ID."""
        return self.query_one('''
            SELECT id, user_id, code, expires_at, attempts, send_count, used_at, created_at
            FROM otp_codes
            WHERE id = %s
        ''', (otp_id,))

    def get_active_otp_for_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        """Return the most recent unused, unexpired OTP for a user, or None.

        Used to dedup rapid re-login OTP sends: reuse an in-flight code
        instead of emailing a new one on every login attempt.
        """
        return self.query_one('''
            SELECT id, user_id, code, expires_at, attempts, send_count, used_at, created_at
            FROM otp_codes
            WHERE user_id = %s AND used_at IS NULL AND expires_at > CURRENT_TIMESTAMP
            ORDER BY created_at DESC
            LIMIT 1
        ''', (user_id,))

    def increment_otp_attempts(self, otp_id: int) -> int:
        """Increment wrong-attempt counter. Returns new attempt count."""
        row = self.query_one('''
            UPDATE otp_codes SET attempts = attempts + 1
            WHERE id = %s
            RETURNING attempts
        ''', (otp_id,))
        return row['attempts'] if row else 0

    def mark_otp_used(self, otp_id: int) -> bool:
        """Mark OTP as used."""
        return self.execute('''
            UPDATE otp_codes SET used_at = CURRENT_TIMESTAMP
            WHERE id = %s AND used_at IS NULL
        ''', (otp_id,)) > 0

    def update_otp_for_resend(self, otp_id: int, new_code: str, new_expires_at: datetime) -> bool:
        """Update OTP code and expiry for a resend, increment send_count, reset attempts."""
        return self.execute('''
            UPDATE otp_codes
            SET code = %s, expires_at = %s, attempts = 0, send_count = send_count + 1, used_at = NULL
            WHERE id = %s AND used_at IS NULL
        ''', (new_code, new_expires_at, otp_id)) > 0

    # --- User CRUD Methods ---

    def get_all(self) -> list[dict]:
        """Get all users with their role information."""
        return self.query_all('''
            SELECT u.*, r.name as role_name, r.description as role_description
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            ORDER BY u.name
        ''')

    def save(self, name: str, email: str = None, phone: str = None,
             role_id: int = None, is_active: bool = True, company: str = None,
             brand: str = None, department: str = None, subdepartment: str = None,
             notify_on_allocation: bool = True, contract_status: str = 'active') -> int:
        """Save a new user. Returns user ID."""
        try:
            # Resolve company_id from the company TEXT (case-insensitive) in the
            # same INSERT. Without this, new users get a NULL company_id and fail
            # every company-scoped feature (e.g. BuyBack create → "No company
            # assigned to your account"), because only the TEXT column is written
            # by the admin UI. NULL when company is blank or matches no company.
            result = self.execute('''
                INSERT INTO users (name, email, phone, role_id, is_active, company, company_id, brand, department, subdepartment, notify_on_allocation, contract_status)
                VALUES (%s, %s, %s, %s, %s, %s,
                        (SELECT id FROM companies WHERE upper(btrim(companies.company)) = upper(btrim(%s)) LIMIT 1),
                        %s, %s, %s, %s, %s)
                RETURNING id
            ''', (name, email, phone, role_id, is_active, company, company, brand, department, subdepartment, notify_on_allocation, contract_status),
                returning=True)
            return result['id']
        except Exception as e:
            if 'unique' in str(e).lower() or 'duplicate' in str(e).lower():
                raise ValueError(f"User with email '{email}' already exists")
            raise

    def update(self, user_id: int, name: str = None, email: str = None,
               phone: str = None, role_id: int = None, is_active: bool = None,
               company: str = None, brand: str = None, department: str = None,
               subdepartment: str = None, notify_on_allocation: bool = None,
               cnp: str = None, birthdate=None, position: str = None,
               contract_work_date=None, contract_status: str = None,
               signature: str = None) -> bool:
        """Update a user. Returns True if updated."""
        updates = []
        params = []
        if name is not None:
            updates.append('name = %s')
            params.append(name)
        if email is not None:
            updates.append('email = %s')
            # Empty/whitespace email → NULL (email-less Viewer accounts). Storing
            # '' would collide on the UNIQUE index for a second email-less user.
            params.append(email.strip() or None if isinstance(email, str) else email)
        if phone is not None:
            updates.append('phone = %s')
            params.append(phone)
        if role_id is not None:
            updates.append('role_id = %s')
            params.append(role_id)
        if is_active is not None:
            updates.append('is_active = %s')
            params.append(is_active)
        if company is not None:
            updates.append('company = %s')
            params.append(company)
            # Keep company_id in sync with the company TEXT (case-insensitive).
            # Editing a user's company previously left company_id stale (pointing
            # at the OLD tenant); re-resolving here keeps the two consistent and
            # fails safe to NULL when the text matches no company.
            updates.append('company_id = (SELECT id FROM companies WHERE upper(btrim(companies.company)) = upper(btrim(%s)) LIMIT 1)')
            params.append(company)
        if brand is not None:
            updates.append('brand = %s')
            params.append(brand)
        if department is not None:
            updates.append('department = %s')
            params.append(department)
        if subdepartment is not None:
            updates.append('subdepartment = %s')
            params.append(subdepartment)
        if notify_on_allocation is not None:
            updates.append('notify_on_allocation = %s')
            params.append(notify_on_allocation)
        if cnp is not None:
            updates.append('cnp = %s')
            params.append(cnp)
        if birthdate is not None:
            updates.append('birthdate = %s')
            params.append(birthdate)
        if position is not None:
            updates.append('position = %s')
            params.append(position)
        if contract_work_date is not None:
            updates.append('contract_work_date = %s')
            params.append(contract_work_date)
        if contract_status is not None:
            updates.append('contract_status = %s')
            params.append(contract_status)
        if signature is not None:
            updates.append('signature = %s')
            params.append(signature if signature else None)
        if not updates:
            return False
        updates.append('updated_at = CURRENT_TIMESTAMP')
        params.append(user_id)
        try:
            return self.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = %s", params) > 0
        except Exception as e:
            if 'unique' in str(e).lower() or 'duplicate' in str(e).lower():
                raise ValueError("User with that email already exists")
            raise

    def delete(self, user_id: int) -> bool:
        """Delete a user."""
        return self.execute('DELETE FROM users WHERE id = %s', (user_id,)) > 0

    def delete_bulk(self, user_ids: list) -> int:
        """Delete multiple users. Returns count deleted."""
        if not user_ids:
            return 0
        placeholders = ','.join(['%s'] * len(user_ids))
        return self.execute(f'DELETE FROM users WHERE id IN ({placeholders})', tuple(user_ids))

    def bulk_update_role(self, user_ids: list, role_id: int) -> int:
        """Update role for multiple users. Returns count updated."""
        if not user_ids:
            return 0
        placeholders = ','.join(['%s'] * len(user_ids))
        return self.execute(
            f'UPDATE users SET role_id = %s WHERE id IN ({placeholders})',
            (role_id, *user_ids)
        )

    def get_managers_for_department(self, department: str, company: str = None) -> list[dict]:
        """Get users assigned as managers for a specific company + department.

        Looks up manager_ids in department_structure, falls back to manager name match.
        Only returns active users with notify_on_allocation enabled.
        """
        if not company or not department:
            return []

        def _work(cursor):
            cursor.execute('''
                SELECT manager_ids, manager
                FROM department_structure
                WHERE company = %s AND department = %s
                LIMIT 1
            ''', (company, department))
            row = cursor.fetchone()
            if not row:
                return []
            manager_ids = row['manager_ids']
            manager_name = row['manager']
            if manager_ids:
                cursor.execute('''
                    SELECT id, name, email, phone, department, subdepartment,
                           company, brand, notify_on_allocation, is_active
                    FROM users
                    WHERE id = ANY(%s)
                          AND is_active = TRUE AND notify_on_allocation = TRUE
                ''', (manager_ids,))
            elif manager_name:
                cursor.execute('''
                    SELECT id, name, email, phone, department, subdepartment,
                           company, brand, notify_on_allocation, is_active
                    FROM users
                    WHERE LOWER(name) = LOWER(%s)
                          AND is_active = TRUE AND notify_on_allocation = TRUE
                ''', (manager_name,))
            else:
                return []
            return [dict_from_row(row) for row in cursor.fetchall()]

        return self.execute_many(_work)

    def set_default_passwords(self, default_password: str = 'changeme123') -> int:
        """Set default password for all users without a password. Returns count updated."""
        password_hash = generate_password_hash(default_password)
        return self.execute('''
            UPDATE users SET password_hash = %s, updated_at = CURRENT_TIMESTAMP
            WHERE password_hash IS NULL OR password_hash = ''
        ''', (password_hash,))
