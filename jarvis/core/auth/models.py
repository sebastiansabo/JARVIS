"""JARVIS Core Auth Models.

User model for Flask-Login authentication.
"""
from flask_login import UserMixin


class User(UserMixin):
    """User class for Flask-Login."""

    def __init__(self, user_data):
        self.id = user_data['id']
        self.email = user_data['email']
        self.name = user_data['name']
        self.phone = user_data.get('phone')
        self.role_id = user_data.get('role_id')
        self.role_name = user_data.get('role_name')
        self.is_active_user = user_data.get('is_active', True)

        # Organizational fields (from responsables migration)
        self.company = user_data.get('company')
        self.company_id = user_data.get('company_id')
        self.brand = user_data.get('brand')
        self.department = user_data.get('department')
        self.subdepartment = user_data.get('subdepartment')
        self.org_unit_id = user_data.get('org_unit_id')
        self.notify_on_allocation = user_data.get('notify_on_allocation', True)
        self.is_ghost = user_data.get('is_ghost', False)
        # Per-user OTP/2FA exemption: when True the user signs in single-factor
        # regardless of role (viewers are already single-factor). Admin-managed.
        self.otp_exempt = user_data.get('otp_exempt', False)

        # Personal details
        self.cnp = user_data.get('cnp')
        self.birthdate = user_data.get('birthdate')
        self.position = user_data.get('position')
        self.contract_work_date = user_data.get('contract_work_date')

        # Role permissions (backward compatible boolean properties)
        self.can_add_invoices = user_data.get('can_add_invoices', False)
        self.can_edit_invoices = user_data.get('can_edit_invoices', False)
        self.can_delete_invoices = user_data.get('can_delete_invoices', False)
        self.can_view_invoices = user_data.get('can_view_invoices', False)
        self.can_access_accounting = user_data.get('can_access_accounting', False)
        self.can_access_settings = user_data.get('can_access_settings', False)
        self.can_access_connectors = user_data.get('can_access_connectors', False)
        self.can_access_templates = user_data.get('can_access_templates', False)
        self.can_access_hr = user_data.get('can_access_hr', False)
        self.is_hr_manager = user_data.get('is_hr_manager', False)

        # New module permissions
        self.can_access_efactura = user_data.get('can_access_efactura', False)
        self.can_access_statements = user_data.get('can_access_statements', False)
        self.can_access_profile = user_data.get('can_access_profile', True)  # All users can access profile
        self.can_access_crm = user_data.get('can_access_crm', False)
        self.can_edit_crm = user_data.get('can_edit_crm', False)
        self.can_delete_crm = user_data.get('can_delete_crm', False)
        self.can_export_crm = user_data.get('can_export_crm', False)
        self.can_access_marketing = user_data.get('can_access_marketing', False)

        # Pontaje visibility permissions
        self.can_view_original_punches = user_data.get('can_view_original_punches', False)
        self.can_view_adjusted_punches = user_data.get('can_view_adjusted_punches', False)
        self.can_adjust_punches = user_data.get('can_adjust_punches', False)

        # CarPark permissions
        self.can_access_carpark = user_data.get('can_access_carpark', False)
        self.can_edit_carpark = user_data.get('can_edit_carpark', False)
        self.can_delete_carpark = user_data.get('can_delete_carpark', False)
        self.can_access_carpark_mobile = user_data.get('can_access_carpark_mobile', False)
        self.can_view_carpark_finance = user_data.get('can_view_carpark_finance', False)

        # Logistics (JARVIS Parc) permissions -- defaults to the same value
        # as can_access_carpark for every role (see schema_logistics.py's
        # backfill); no independent Setări → Roluri control yet.
        self.can_access_logistics = user_data.get('can_access_logistics', False)
        # Flux 01 D7: a Sales-only opt-in that opens ONLY the delivery surface
        # (request/date/accessories/documents), never the rest of Parc. Off by
        # default; honoured by logistics' delivery_surface_required decorator.
        self.can_request_delivery = user_data.get('can_request_delivery', False)

        # Buyback permissions
        self.can_access_buyback = user_data.get('can_access_buyback', False)

        # Permission mapping for has_permission method
        self._permission_map = {
            'system.settings': self.can_access_settings,
            'invoices.view': self.can_view_invoices,
            'invoices.add': self.can_add_invoices,
            'invoices.edit': self.can_edit_invoices,
            'invoices.delete': self.can_delete_invoices,
            'accounting.dashboard': self.can_access_accounting,
            'accounting.templates': self.can_access_templates,
            'accounting.connectors': self.can_access_connectors,
            'efactura.access': self.can_access_efactura,
            'statements.access': self.can_access_statements,
            'profile.access': self.can_access_profile,
            'hr.access': self.can_access_hr,
            'hr.manager': self.is_hr_manager,
            'crm.access': self.can_access_crm,
            'crm.edit': self.can_edit_crm,
            'crm.delete': self.can_delete_crm,
            'crm.export': self.can_export_crm,
            'carpark.access': self.can_access_carpark,
            'carpark.edit': self.can_edit_carpark,
            'carpark.delete': self.can_delete_carpark,
            'carpark.finance': self.can_view_carpark_finance,
            'logistics.access': self.can_access_logistics,
            'buyback.access': self.can_access_buyback,
        }

    @property
    def is_active(self):
        return self.is_active_user

    def has_permission(self, module: str, permission: str = None) -> bool:
        """
        Check if user has a specific permission.
        Usage:
            user.has_permission('invoices', 'add')  # Check invoices.add
            user.has_permission('invoices.add')     # Also works
        """
        if permission is None and '.' in module:
            # Allow 'module.permission' format
            module, permission = module.split('.', 1)

        perm_key = f"{module}.{permission}"
        return self._permission_map.get(perm_key, False)

    def can_access_main_apps(self) -> bool:
        """Check if user can access main application modules (accounting, invoices, HR).

        Users without access to any main module should be redirected to their profile.
        """
        return (
            self.can_access_accounting or
            self.can_view_invoices or
            self.can_add_invoices or
            self.can_access_hr
        )
