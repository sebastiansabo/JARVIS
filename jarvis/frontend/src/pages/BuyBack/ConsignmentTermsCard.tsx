import type { ConsignmentTerms } from '@/types/buyback'

/**
 * Read-only summary of the consignment terms the agency is PROPOSING to the
 * seller (shown while the record awaits the seller's accept/refuse). Shared by
 * the full BuyBack console ActionPanel and the Hub's in-panel decision view so
 * the wording can't drift between the two surfaces.
 *
 * Labels are deliberately explicit about ownership of each number — the owner
 * receives "Preț propus spre consignație"; "Comision agenție" is OUR cut; and
 * the helper line states who sells the car — because the terse originals
 * ("Preț proprietar") read ambiguously (owner's asking price vs. our proposal).
 */
export default function ConsignmentTermsCard({ terms }: { terms: ConsignmentTerms }) {
  return (
    <div className="space-y-0.5 rounded-md border border-border p-2 text-xs">
      <p className="font-medium">Termeni consignație propuși de agenție</p>
      <p className="text-muted-foreground">
        → proprietarul primește prețul de mai jos; vânzarea o facem noi
      </p>
      <p>Preț propus spre consignație: {terms.owner_price != null ? `${terms.owner_price} €` : '—'}</p>
      <p>
        Comision agenție:{' '}
        {terms.commission_type === 'percent'
          ? `${terms.commission_value}%`
          : `${terms.commission_value} €`}
      </p>
      <p>Preț minim de vânzare: {terms.min_sale_price != null ? `${terms.min_sale_price} €` : '—'}</p>
      {terms.contract_number && <p>Nr. contract: {terms.contract_number}</p>}
      {(terms.agreement_date || terms.expiry_date) && (
        <p>
          Valabil: {terms.agreement_date ?? '—'} → {terms.expiry_date ?? '—'}
        </p>
      )}
    </div>
  )
}
