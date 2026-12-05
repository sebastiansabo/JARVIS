export interface User {
  id: number
  email: string
  name: string
  role_id: number
  role_name: string
  is_active: boolean
  company?: string
  company_id?: number
  brand?: string
  department?: string
  subdepartment?: string
  can_add_invoices: boolean
  can_edit_invoices: boolean
  can_delete_invoices: boolean
  can_view_invoices: boolean
  can_access_dashboard: boolean
  can_access_accounting: boolean
  can_access_settings: boolean
  can_access_connectors: boolean
  can_access_templates: boolean
  can_access_hr: boolean
  can_access_efactura: boolean
  can_access_statements: boolean
  is_hr_manager: boolean
  can_access_crm: boolean
  can_access_field_sales: boolean
  can_access_marketing: boolean
  can_access_approvals: boolean
  can_access_dms: boolean
  can_access_forms: boolean
  can_access_ai_agent: boolean
  can_edit_crm: boolean
  can_delete_crm: boolean
  can_export_crm: boolean
  can_view_original_punches: boolean
  can_view_adjusted_punches: boolean
  can_adjust_punches: boolean
  can_access_carpark: boolean
  can_access_courtesy: boolean
  can_edit_carpark: boolean
  can_access_buyback: boolean
  can_delete_carpark: boolean
  can_access_carpark_mobile: boolean
  can_view_carpark_finance: boolean
  can_access_logistics: boolean
  // Flux 01 D7: Sales-only opt-in that opens ONLY the delivery surface.
  can_request_delivery?: boolean
  can_access_service: boolean
  can_access_ticketing: boolean
  can_access_controlling: boolean
  can_access_vouchers: boolean
  can_access_facturare: boolean
  // Full v2 permissions map — "module.entity.action" → bool (for sidebar/tab visibility)
  permissions?: Record<string, boolean>
  // Scope values for granted permissions — "module.entity.action" → 'own'|'department'|'all'
  permission_scopes?: Record<string, string>
  // Mandatory consent-documents gate (core/consents) — present on /api/auth/current-user
  consents_complete?: boolean
  pending_consents_count?: number
}

export interface ApiResponse<T = unknown> {
  success: boolean
  data?: T
  error?: string
  details?: Record<string, string>
}
