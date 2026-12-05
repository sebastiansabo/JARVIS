"""Auth module routes.

All authentication, user management, employee management, password management,
and event log routes.
"""
import os
import time
import threading
from flask import jsonify, request, render_template, redirect, url_for, flash, session, current_app, make_response
from flask_login import login_required, login_user, logout_user, current_user

from . import auth_bp
from .models import User
from .repositories import UserRepository, EventRepository
from core.utils.api_helpers import admin_required, error_response, safe_error_response, RateLimiter

_user_repo = UserRepository()
_event_repo = EventRepository()
_auth_limiter = RateLimiter()

from core.roles.repositories.role_repository import RoleRepository
_role_repo = RoleRepository()


def _role_is_viewer(role_id) -> bool:
    """True if role_id belongs to the 'Viewer' role. Viewers may lack an email
    (they log in by phone), so email is optional only for them."""
    if not role_id:
        return False
    role = _role_repo.get(role_id)
    return bool(role and (role.get('name') or '').strip().lower() == 'viewer')

SUPERADMIN_EMAIL = os.environ.get('SUPERADMIN_EMAIL', 'sebastian.sabo@autoworld.ro')


def _is_superadmin(user_id: int) -> bool:
    """Return True if user_id belongs to the protected superadmin account."""
    user = _user_repo.get_by_id(user_id)
    return bool(user and (user.get('email') or '').lower() == SUPERADMIN_EMAIL)

# Lazy-initialized password reset service
_auth_service = None


def _get_auth_service():
    global _auth_service
    if _auth_service is None:
        from core.auth.services import AuthService
        _auth_service = AuthService()
    return _auth_service


def _log_event(event_type, description=None, entity_type=None, entity_id=None, details=None):
    """Log user event with current user info."""
    user_id = current_user.id if current_user.is_authenticated else None
    user_email = current_user.email if current_user.is_authenticated else None
    ip_address = request.remote_addr if request else None
    user_agent = request.headers.get('User-Agent', '')[:500] if request else None

    _event_repo.log_event(
        event_type=event_type,
        event_description=description,
        user_id=user_id,
        user_email=user_email,
        entity_type=entity_type,
        entity_id=entity_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details
    )


# ============== AUTHENTICATION ROUTES ==============

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login page and form handler."""
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        allowed, retry_after = _auth_limiter.is_allowed(
            f'login:{request.remote_addr}', max_requests=10, window_seconds=300)
        if not allowed:
            flash(f'Too many login attempts. Try again in {retry_after} seconds.', 'error')
            return render_template('core/login.html')

        identifier = request.form.get('email', '').strip()
        password = request.form.get('password', '')

        if not identifier or not password:
            flash('Please enter both your email/phone and password.', 'error')
            return render_template('core/login.html')

        via_phone = '@' not in identifier

        user_data = _user_repo.authenticate_identifier(identifier, password)
        if user_data:
            user = User(user_data)
            is_viewer = (user.role_name or '').strip().lower() == 'viewer'

            # Phone sign-in is restricted to Viewer accounts.
            if via_phone and not is_viewer:
                _log_event('login_failed',
                           f'Phone login rejected for non-viewer {identifier}',
                           details={'platform': 'web', 'reason': 'phone_login_nonviewer'})
                flash('Phone sign-in is only available for viewer accounts. '
                      'Please use your email address.', 'error')
                return render_template('core/login.html')

            remember = request.form.get('remember') == 'on'
            next_page = request.args.get('next')
            if next_page and (not next_page.startswith('/') or next_page.startswith('//')):
                next_page = None

            # Single-factor sign-in: viewers by role, OR any user an admin has
            # explicitly exempted from OTP (otp_exempt). Everyone else gets 2FA.
            if is_viewer or user.otp_exempt:
                login_user(user, remember=remember)
                _user_repo.update_last_login(user.id)
                _factor = 'viewer' if is_viewer else 'otp-exempt'
                _log_event('login', f'{user.email} logged in (single-factor, {_factor})',
                           details={'platform': 'web', 'factor': _factor})
                return redirect(next_page or url_for('index'))

            # Non-viewers: existing trusted-device + OTP 2FA flow.
            auth_svc = _get_auth_service()
            cookie = request.cookies.get(auth_svc.TRUSTED_COOKIE_NAME)
            if auth_svc.validate_trusted_device_cookie(
                cookie, user.id, current_app.secret_key
            ):
                login_user(user, remember=remember)
                _user_repo.update_last_login(user.id)
                _log_event('login', f'User {user.email} logged in (trusted device)',
                           details={'platform': 'web', 'factor': 'trusted-device'})
                return redirect(next_page or url_for('index'))

            otp_allowed, otp_retry = _auth_limiter.is_allowed(
                f'otp:{user.id}', max_requests=3, window_seconds=600)
            if not otp_allowed:
                flash(f'Too many verification attempts. Try again in {otp_retry} seconds.', 'error')
                return render_template('core/login.html')

            otp_id, email_sent, error = auth_svc.generate_and_send_otp(
                user.id, user.email, user.name, current_app.secret_key)

            if not otp_id:
                flash('An error occurred. Please try again.', 'error')
                return render_template('core/login.html')

            session['otp_pending'] = {
                'user_id': user.id,
                'otp_id': otp_id,
                'remember': remember,
                'next_page': next_page,
                'created_at': time.time(),
            }

            if not email_sent:
                flash('Failed to send verification code. You can retry on the next page.', 'error')

            return redirect(url_for('auth.verify_otp'))
        else:
            reason = _user_repo.classify_login_failure(identifier)
            _log_event('login_failed', f'Failed login attempt for {identifier}',
                       details={'platform': 'web', 'reason': reason})
            flash('Invalid credentials.', 'error')

    return render_template('core/login.html')


@auth_bp.route('/login/verify', methods=['GET', 'POST'])
def verify_otp():
    """OTP verification page and handler."""
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    pending = session.get('otp_pending')
    if not pending:
        flash('Please log in first.', 'error')
        return redirect(url_for('auth.login'))

    # Session timeout (10 minutes)
    if time.time() - pending.get('created_at', 0) > 600:
        session.pop('otp_pending', None)
        flash('Verification session expired. Please log in again.', 'error')
        return redirect(url_for('auth.login'))

    if request.method == 'POST':
        submitted_code = request.form.get('otp_code', '').strip()
        if not submitted_code:
            flash('Please enter the verification code.', 'error')
            return _render_verify_page(pending)

        auth_svc = _get_auth_service()
        success, error = auth_svc.verify_otp(pending['otp_id'], submitted_code, current_app.secret_key)

        if success:
            # OTP verified — complete login
            user_data = _user_repo.get_by_id(pending['user_id'])
            if not user_data:
                session.pop('otp_pending', None)
                flash('User not found. Please log in again.', 'error')
                return redirect(url_for('auth.login'))

            user = User(user_data)
            login_user(user, remember=pending.get('remember', False))
            _user_repo.update_last_login(user.id)
            _log_event('login', f'User {user.email} logged in (OTP verified)',
                       details={'platform': 'web', 'factor': 'otp'})

            next_page = pending.get('next_page')
            session.pop('otp_pending', None)

            # Set trusted device cookie
            resp = make_response(redirect(next_page or url_for('index')))
            cookie_value = auth_svc.create_trusted_device_cookie(
                user.id, current_app.secret_key
            )
            resp.set_cookie(
                auth_svc.TRUSTED_COOKIE_NAME,
                cookie_value,
                max_age=auth_svc.TRUSTED_DEVICE_MAX_AGE,
                httponly=True,
                secure=not current_app.debug,
                samesite='Lax',
            )
            return resp
        else:
            # OTP stage failed (wrong/expired code, too many attempts). Password
            # already succeeded, so this never hits the login_failed path above —
            # audit it explicitly or an OTP-stuck user is invisible everywhere.
            _log_event('login_otp_failed',
                       f'OTP verification failed for user {pending.get("user_id")}',
                       details={'platform': 'web', 'reason': 'otp_failed',
                                'user_id': pending.get('user_id'), 'detail': error})
            # Errors that indicate the OTP session is invalid — redirect to login
            if 'Please log in again' in error or 'Please request a new' in error:
                session.pop('otp_pending', None)
                flash(error, 'error')
                return redirect(url_for('auth.login'))
            flash(error, 'error')

    return _render_verify_page(pending)


def _render_verify_page(pending: dict):
    """Render the OTP verify page with countdown seconds."""
    otp = _user_repo.get_otp(pending['otp_id'])
    seconds_remaining = 0
    if otp and not otp.get('used_at'):
        from datetime import datetime, timezone
        expires = otp['expires_at']
        if isinstance(expires, str):
            expires = datetime.fromisoformat(expires)
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        diff = (expires - datetime.now(timezone.utc)).total_seconds()
        seconds_remaining = max(0, int(diff))
    return render_template('core/verify_otp.html', seconds_remaining=seconds_remaining)


@auth_bp.route('/login/resend-otp', methods=['POST'])
def resend_otp():
    """Resend OTP code."""
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    pending = session.get('otp_pending')
    if not pending:
        flash('Please log in first.', 'error')
        return redirect(url_for('auth.login'))

    user_data = _user_repo.get_by_id(pending['user_id'])
    if not user_data:
        session.pop('otp_pending', None)
        flash('Session invalid. Please log in again.', 'error')
        return redirect(url_for('auth.login'))

    auth_svc = _get_auth_service()
    success, error, blocked = auth_svc.resend_otp(
        pending['otp_id'], user_data['email'], user_data['name'], current_app.secret_key)

    if blocked:
        session.pop('otp_pending', None)
        flash(error, 'error')
        return redirect(url_for('auth.login'))

    if success:
        flash('New verification code sent to your email.', 'info')
    else:
        flash(error or 'Failed to send code. Please try again.', 'error')

    return redirect(url_for('auth.verify_otp'))


@auth_bp.route('/logout')
@login_required
def logout():
    """Logout current user."""
    _log_event('logout', f'User {current_user.email} logged out')
    logout_user()
    flash('You have been logged out.', 'info')
    resp = make_response(redirect(url_for('auth.login')))
    resp.delete_cookie('jarvis_trusted_device')
    return resp


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    """Forgot password page and form handler."""
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        allowed, retry_after = _auth_limiter.is_allowed(
            f'forgot:{request.remote_addr}', max_requests=5, window_seconds=900)
        if not allowed:
            flash(f'Too many requests. Try again in {retry_after} seconds.', 'error')
            return redirect(url_for('auth.forgot_password'))

        email = request.form.get('email', '').strip()
        base_url = request.host_url
        _get_auth_service().request_password_reset(email, base_url)

        _log_event('password_reset_requested', f'Password reset requested for {email}')

        flash('If an account exists with that email, a reset link has been sent.', 'info')
        return redirect(url_for('auth.forgot_password'))

    return render_template('core/forgot_password.html')


@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    """Reset password page and form handler."""
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    auth_svc = _get_auth_service()
    token_data = auth_svc.validate_reset_token(token)
    if not token_data:
        flash('This reset link is invalid or has expired.', 'error')
        return redirect(url_for('auth.forgot_password'))

    if request.method == 'POST':
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if new_password != confirm_password:
            flash('Passwords do not match.', 'error')
            return render_template('core/reset_password.html', token=token)

        result = auth_svc.reset_password(token, new_password)
        if result.success:
            _log_event('password_reset_completed',
                       f'Password reset completed for {token_data["email"]}')
            flash('Your password has been reset. You can now sign in.', 'success')
            return redirect(url_for('auth.login'))
        else:
            flash(result.error, 'error')
            return render_template('core/reset_password.html', token=token)

    return render_template('core/reset_password.html', token=token)


@auth_bp.route('/api/auth/current-user')
def api_current_user():
    """Get current user info for UI."""
    if current_user.is_authenticated:
        # Derive module access flags from v2 permission schema (source of truth).
        # Falls back to roles table booleans when no explicit v2 entry exists.
        from core.roles.repositories.permission_repository import PermissionRepository as _PermRepo
        _perm_repo = _PermRepo()
        mod_access = _perm_repo.get_module_access_map(current_user.role_id) if current_user.role_id else {}
        all_perms = _perm_repo.get_all_role_permissions(current_user.role_id) if current_user.role_id else {}
        perm_scopes = _perm_repo.get_all_role_permission_scopes(current_user.role_id) if current_user.role_id else {}

        # Mandatory consent-documents gate status — single 2-query pass
        # (never call is_complete()/pending_count() separately here; this
        # endpoint runs on ~every request).
        from core.consents.services.consent_service import ConsentService as _ConsentSvc
        _consent_status = _ConsentSvc().get_status(current_user.id)

        def _access(module_key, fallback_attr):
            if module_key in mod_access:
                return mod_access[module_key]
            if not fallback_attr:
                return False
            return bool(getattr(current_user, fallback_attr, False))

        return jsonify({
            'authenticated': True,
            'user': {
                'id': current_user.id,
                'name': current_user.name,
                'email': current_user.email,
                'role_id': current_user.role_id,
                'role_name': current_user.role_name,
                'is_active': current_user.is_active,
                'company': current_user.company,
                'company_id': current_user.company_id,
                'brand': current_user.brand,
                'department': current_user.department,
                'subdepartment': current_user.subdepartment,
                'can_add_invoices': current_user.can_add_invoices,
                'can_edit_invoices': current_user.can_edit_invoices,
                'can_delete_invoices': current_user.can_delete_invoices,
                'can_view_invoices': current_user.can_view_invoices,
                # Module access — driven by v2 permission matrix
                'can_access_dashboard':  _access('dashboard',  'can_access_accounting'),
                'can_access_accounting': _access('accounting', 'can_access_accounting'),
                'can_access_settings':   _access('settings',   'can_access_settings'),
                'can_access_hr':         _access('hr',         'can_access_hr'),
                'can_access_efactura':   _access('efactura',   'can_access_efactura'),
                'can_access_statements': _access('statements', 'can_access_statements'),
                'can_access_crm':        _access('sales',      'can_access_crm'),
                'can_access_marketing':  _access('marketing',  'can_access_marketing'),
                'can_access_approvals':  _access('approvals',  'can_access_approvals'),
                'can_access_dms':        _access('dms',        'can_access_dms'),
                'can_access_ai_agent':   _access('ai_agent',   'can_access_ai_agent'),
                'can_access_forms':      _access('forms',      'can_access_forms'),
                'can_access_digest':     _access('digest',     'can_access_digest'),
                'can_access_chat':       _access('digest',     'can_access_digest'),
                'can_access_field_sales': _access('field_sales', None),
                'can_access_carpark':    _access('carpark',     'can_access_carpark'),
                # Logistics (JARVIS Parc) -- no permissions_v2 module seeded
                # yet, so this always falls back to the role column, which
                # schema_logistics.py's backfill keeps mirrored to
                # can_access_carpark (see models.py/schema_logistics.py).
                'can_access_logistics':  _access('logistics',    'can_access_logistics'),
                # Flux 01 D7 Sales-only delivery-surface opt-in (role column; no
                # v2 module). Never grants the rest of Parc.
                'can_request_delivery':  getattr(current_user, 'can_request_delivery', False),
                # Courtesy-car ("Mașini de curtoazie") Hub tile — its own matrix
                # module. Its v2 grants are seeded to mirror each role's CarPark
                # grant (see _seed_sidebar_permissions_v2), so no role loses the
                # tile on deploy; admins can then toggle it independently. The
                # can_access_carpark fallback here only covers the transient
                # pre-migration window before that seed runs.
                'can_access_courtesy':   _access('courtesy',    'can_access_carpark'),
                'can_access_buyback':    _access('buyback',     'can_access_buyback'),
                'can_access_service':    _access('service',     None),
                'can_access_ticketing':  _access('ticketing',   None),
                'can_access_controlling': _access('controlling', None),
                'can_access_vouchers':   _access('vouchers',    None),
                'can_access_facturare':  _access('facturare',   None),
                'can_edit_carpark':      current_user.can_edit_carpark,
                'can_delete_carpark':    current_user.can_delete_carpark,
                'can_view_carpark_finance': current_user.can_view_carpark_finance,
                # Legacy / granular flags still read from role
                'can_access_connectors': current_user.can_access_connectors,
                'can_access_templates': current_user.can_access_templates,
                'is_hr_manager': current_user.is_hr_manager,
                'can_edit_crm': current_user.can_edit_crm,
                'can_delete_crm': current_user.can_delete_crm,
                'can_export_crm': current_user.can_export_crm,
                'can_view_original_punches': current_user.can_view_original_punches,
                'can_view_adjusted_punches': current_user.can_view_adjusted_punches,
                'can_adjust_punches': current_user.can_adjust_punches,
                # Full v2 permissions map for fine-grained UI (sidebar, tabs)
                # Keys: "module.entity.action" → bool
                'permissions': all_perms,
                # Scope values for granted permissions — "module.entity.action" → scope string
                # Used by HR module to determine team filter behavior without extra round-trip
                'permission_scopes': perm_scopes,
                # Mandatory consent-documents gate — read by the frontend gate
                'consents_complete': _consent_status['complete'],
                'pending_consents_count': _consent_status['pending_count'],
            }
        })
    return jsonify({'authenticated': False})


@auth_bp.route('/api/auth/change-password', methods=['POST'])
@login_required
def api_change_password():
    """Change current user's password."""
    data = request.get_json()
    current_password = data.get('current_password', '')
    new_password = data.get('new_password', '')

    if not current_password or not new_password:
        return jsonify({'success': False, 'error': 'Both current and new passwords are required'}), 400

    if len(new_password) < 10:
        return jsonify({'success': False, 'error': 'New password must be at least 10 characters'}), 400

    user_data = _user_repo.authenticate(current_user.email, current_password)
    if not user_data:
        return jsonify({'success': False, 'error': 'Current password is incorrect'}), 400

    _user_repo.update_password(current_user.id, new_password)
    _log_event('password_changed', 'User changed their password')

    return jsonify({'success': True, 'message': 'Password changed successfully'})


@auth_bp.route('/api/heartbeat', methods=['POST'])
@login_required
def api_heartbeat():
    """Keep-alive — returns instantly, updates last_seen in background."""
    user_id = current_user.id
    threading.Thread(
        target=lambda: _user_repo.update_last_seen(user_id),
        daemon=True
    ).start()
    return jsonify({'success': True})


@auth_bp.route('/api/online-users')
@login_required
def api_online_users():
    """Get count and list of currently online users (active in last 3 minutes)."""
    result = _user_repo.get_online_count(minutes=3)
    return jsonify(result)


# ============== USER MANAGEMENT ==============

@auth_bp.route('/api/users', methods=['GET'])
@login_required
def api_get_users():
    """Get all users with role information."""
    from core.organization.ghost import can_see_ghosts
    users = _user_repo.get_all()
    if not can_see_ghosts(current_user.id):
        # Non-ghost-admins must never see who is flagged is_ghost (spec §8).
        for u in users:
            u.pop('is_ghost', None)
    return jsonify(users)


@auth_bp.route('/api/users/<int:user_id>', methods=['GET'])
@login_required
def api_get_user(user_id):
    """Get a specific user with role information.
    Users can view their own profile; admin required for others.
    """
    if user_id != current_user.id and not current_user.can_access_settings:
        return error_response('Permission denied', 403)
    user = _user_repo.get_by_id(user_id)
    if user:
        return jsonify(user)
    return error_response('User not found', 404)


@auth_bp.route('/api/users', methods=['POST'])
@admin_required
def api_create_user():
    """Create a new user."""
    data = request.get_json()
    name = data.get('name', '').strip() if data.get('name') else ''
    email = data.get('email', '').strip() if data.get('email') else ''
    phone = data.get('phone', '').strip() if data.get('phone') else ''
    password = data.get('password', '').strip() if data.get('password') else ''
    role_id = data.get('role_id')
    is_viewer = _role_is_viewer(role_id)

    if not name:
        return error_response('Name is required')
    if not email and not is_viewer:
        return error_response('Email is required')
    if is_viewer and not email and not phone:
        return error_response('A viewer needs an email or a phone number')

    try:
        user_id = _user_repo.save(
            name=name,
            email=email or None,
            phone=phone if phone else None,
            role_id=role_id,
            is_active=data.get('is_active', True)
        )
        if password:
            _user_repo.update_password(user_id, password)
        return jsonify({'success': True, 'id': user_id})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return safe_error_response(e)


@auth_bp.route('/api/users/<int:user_id>', methods=['PUT'])
@admin_required
def api_update_user(user_id):
    """Update a user."""
    data = request.get_json()
    if _is_superadmin(user_id):
        data.pop('role_id', None)
        data['is_active'] = True

    # Email is optional only for Viewer accounts (who then need a phone). Enforce
    # against the effective role/email/phone (payload value, else existing).
    existing = _user_repo.get_by_id(user_id)
    if not existing:
        return jsonify({'success': False, 'error': 'User not found'}), 404

    def _eff(key):
        if key in data:
            v = data[key]
            return v.strip() if isinstance(v, str) else v
        return existing.get(key)

    is_viewer = _role_is_viewer(data.get('role_id', existing.get('role_id')))
    eff_email, eff_phone = _eff('email'), _eff('phone')
    if not eff_email and not is_viewer:
        return jsonify({'success': False, 'error': 'Email is required'}), 400
    if is_viewer and not eff_email and not eff_phone:
        return jsonify({'success': False, 'error': 'A viewer needs an email or a phone number'}), 400

    try:
        updated = _user_repo.update(
            user_id=user_id,
            name=data.get('name'),
            email=data.get('email'),
            phone=data.get('phone'),
            role_id=data.get('role_id'),
            is_active=data.get('is_active'),
            notify_on_allocation=data.get('notify_on_allocation'),
            company=data.get('company'),
            brand=data.get('brand'),
            department=data.get('department'),
            subdepartment=data.get('subdepartment'),
            cnp=data.get('cnp'),
            birthdate=data.get('birthdate'),
            position=data.get('position'),
            contract_work_date=data.get('contract_work_date'),
            contract_status=data.get('contract_status'),
        )
        if updated:
            password = data.get('password', '').strip() if data.get('password') else ''
            if password:
                _user_repo.update_password(user_id, password)
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'User not found'}), 404
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return safe_error_response(e)


@auth_bp.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_required
def api_delete_user(user_id):
    """Delete a user."""
    if _is_superadmin(user_id):
        return jsonify({'success': False, 'error': 'This account cannot be deleted'}), 403
    if _user_repo.delete(user_id):
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'User not found'}), 404


@auth_bp.route('/api/users/can-manage-ghosts', methods=['GET'])
@login_required
def api_can_manage_ghosts():
    """Whether the current user is a ghost-visibility super-admin."""
    from core.organization.ghost import can_see_ghosts
    return jsonify({'can_manage_ghosts': can_see_ghosts(current_user.id)})


@auth_bp.route('/api/users/<int:user_id>/ghost', methods=['PUT'])
@login_required
def api_set_user_ghost(user_id):
    """Toggle a user's ghost (leadership-privacy) flag. Ghost-admin only."""
    from core.organization.ghost import can_see_ghosts, invalidate_ghost_cache
    if not can_see_ghosts(current_user.id):
        return jsonify({'error': 'forbidden'}), 403
    data = request.get_json(silent=True) or {}
    is_ghost = bool(data.get('is_ghost'))
    _user_repo.set_ghost(user_id, is_ghost)
    invalidate_ghost_cache()
    return jsonify({'success': True, 'is_ghost': is_ghost})


@auth_bp.route('/api/users/<int:user_id>/otp-exempt', methods=['PUT'])
@admin_required
def api_set_user_otp_exempt(user_id):
    """Exempt (or re-enable) a user from OTP/2FA at login. Admin only.

    Security-sensitive: audit-logged with actor + target + new state. When
    exempt, the user signs in single-factor regardless of role.
    """
    data = request.get_json(silent=True) or {}
    otp_exempt = bool(data.get('otp_exempt'))
    _user_repo.set_otp_exempt(user_id, otp_exempt)
    _log_event('user_otp_exempt_changed',
               f'{current_user.email} set otp_exempt={otp_exempt} for user_id={user_id}')
    return jsonify({'success': True, 'otp_exempt': otp_exempt})


@auth_bp.route('/api/users/bulk-delete', methods=['POST'])
@admin_required
def api_bulk_delete_users():
    """Delete multiple users."""
    data = request.get_json()
    user_ids = data.get('ids', [])
    if not user_ids:
        return jsonify({'success': False, 'error': 'No IDs provided'}), 400
    try:
        user_ids = [int(id) for id in user_ids]
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Invalid ID format'}), 400
    user_ids = [uid for uid in user_ids if not _is_superadmin(uid)]
    deleted_count = _user_repo.delete_bulk(user_ids)
    return jsonify({'success': True, 'deleted': deleted_count})


@auth_bp.route('/api/users/bulk-update-role', methods=['POST'])
@admin_required
def api_bulk_update_role():
    """Set role for multiple users."""
    data = request.get_json()
    user_ids = data.get('ids', [])
    role_id = data.get('role_id')
    if not user_ids or not role_id:
        return jsonify({'success': False, 'error': 'IDs and role_id required'}), 400
    try:
        user_ids = [int(uid) for uid in user_ids]
        role_id = int(role_id)
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Invalid format'}), 400
    user_ids = [uid for uid in user_ids if not _is_superadmin(uid)]
    if not user_ids:
        return jsonify({'success': True, 'updated': 0})
    updated = _user_repo.bulk_update_role(user_ids, role_id)
    return jsonify({'success': True, 'updated': updated})


# ============== EMPLOYEE MANAGEMENT (legacy alias) ==============

@auth_bp.route('/api/employees', methods=['GET'])
@login_required
def api_get_employees():
    """Get all users as employees."""
    users = _user_repo.get_all()
    for user in users:
        user['departments'] = user.get('department')
    return jsonify(users)


@auth_bp.route('/api/employees/<int:employee_id>', methods=['GET'])
@login_required
def api_get_employee(employee_id):
    """Get a specific user as employee.
    Users can view their own record; admin required for others.
    """
    if employee_id != current_user.id and not current_user.can_access_settings:
        return error_response('Permission denied', 403)
    user = _user_repo.get_by_id(employee_id)
    if user:
        user['departments'] = user.get('department')
        return jsonify(user)
    return error_response('Employee not found', 404)


@auth_bp.route('/api/employees', methods=['POST'])
@admin_required
def api_create_employee():
    """Create a new user/employee."""
    data = request.get_json()
    name = data.get('name', '').strip()
    email = data.get('email', '').strip() if data.get('email') else None
    phone = data.get('phone', '').strip() if data.get('phone') else None
    department = data.get('department') or data.get('departments')
    department = department.strip() if department else None
    subdepartment = data.get('subdepartment', '').strip() if data.get('subdepartment') else None
    company = data.get('company', '').strip() if data.get('company') else None
    brand = data.get('brand', '').strip() if data.get('brand') else None

    if not name:
        return error_response('Name is required')

    try:
        user_id = _user_repo.save(
            name=name,
            email=email,
            phone=phone,
            department=department,
            subdepartment=subdepartment,
            company=company,
            brand=brand,
            notify_on_allocation=data.get('notify_on_allocation', True),
            is_active=data.get('is_active', True)
        )
        return jsonify({'success': True, 'id': user_id})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return safe_error_response(e)


@auth_bp.route('/api/employees/<int:employee_id>', methods=['PUT'])
@admin_required
def api_update_employee(employee_id):
    """Update a user/employee."""
    data = request.get_json()
    department = data.get('department') if data.get('department') is not None else data.get('departments')
    try:
        updated = _user_repo.update(
            user_id=employee_id,
            name=data.get('name'),
            email=data.get('email'),
            phone=data.get('phone'),
            department=department,
            subdepartment=data.get('subdepartment'),
            company=data.get('company'),
            brand=data.get('brand'),
            notify_on_allocation=data.get('notify_on_allocation'),
            is_active=data.get('is_active'),
            contract_status=data.get('contract_status'),
        )
        if updated:
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Employee not found'}), 404
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return safe_error_response(e)


@auth_bp.route('/api/employees/<int:employee_id>', methods=['DELETE'])
@admin_required
def api_delete_employee(employee_id):
    """Delete a user/employee."""
    if _user_repo.delete(employee_id):
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Employee not found'}), 404


# ============== PASSWORD MANAGEMENT ==============

@auth_bp.route('/api/auth/update-profile', methods=['POST'])
@login_required
def api_update_profile():
    """Update current user's profile (name, phone)."""
    data = request.get_json()
    name = data.get('name', '').strip()
    phone = data.get('phone', '').strip() or None

    if not name:
        return jsonify({'success': False, 'error': 'Name is required'}), 400
    if len(name) < 2:
        return jsonify({'success': False, 'error': 'Name must be at least 2 characters'}), 400

    _user_repo.update(current_user.id, name=name, phone=phone)
    _event_repo.log_event('profile_updated', event_description=f'User updated their profile: name={name}')
    return jsonify({'success': True, 'message': 'Profile updated successfully', 'name': name})


@auth_bp.route('/api/users/<int:user_id>/set-password', methods=['POST'])
@login_required
def api_set_user_password(user_id):
    """Admin route to set a user's password."""
    if not current_user.can_access_settings:
        return jsonify({'success': False, 'error': 'Permission denied'}), 403

    data = request.get_json()
    new_password = data.get('password', '')
    if not new_password or len(new_password) < 10:
        return jsonify({'success': False, 'error': 'Password must be at least 10 characters'}), 400

    user = _user_repo.get_by_id(user_id)
    if not user:
        return jsonify({'success': False, 'error': 'User not found'}), 404

    _user_repo.update_password(user_id, new_password)
    _event_repo.log_event('admin_password_reset', event_description=f'Password reset for user {user["email"]}', entity_type='user', entity_id=user_id)
    return jsonify({'success': True, 'message': f'Password set for {user["name"]}'})


@auth_bp.route('/api/users/set-default-passwords', methods=['POST'])
@login_required
def api_set_default_passwords():
    """Set default password for all users without one."""
    if not current_user.can_access_settings:
        return jsonify({'success': False, 'error': 'Permission denied'}), 403

    data = request.get_json() or {}
    default_password = data.get('password')
    if not default_password or len(default_password) < 10:
        return jsonify({'success': False, 'error': 'Password is required and must be at least 10 characters'}), 400
    updated_count = _user_repo.set_default_passwords(default_password)
    _event_repo.log_event('bulk_password_set', event_description=f'Set default password for {updated_count} users')
    return jsonify({
        'success': True,
        'message': f'Default password set for {updated_count} users',
        'updated_count': updated_count
    })


# ============== EVENT LOG ==============

@auth_bp.route('/api/events', methods=['GET'])
@login_required
def api_get_events():
    """Get user events/audit log."""
    if not current_user.can_access_settings:
        return jsonify({'success': False, 'error': 'Permission denied'}), 403

    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)
    user_id = request.args.get('user_id', type=int)
    event_type = request.args.get('event_type', '')
    entity_type = request.args.get('entity_type', '')

    events = _event_repo.get_events(
        limit=limit,
        offset=offset,
        user_id=user_id if user_id else None,
        event_type=event_type if event_type else None,
        entity_type=entity_type if entity_type else None
    )
    return jsonify(events)


@auth_bp.route('/api/events/types', methods=['GET'])
@login_required
def api_get_event_types():
    """Get distinct event types for filtering."""
    if not current_user.can_access_settings:
        return jsonify({'success': False, 'error': 'Permission denied'}), 403
    return jsonify(_event_repo.get_event_types())
