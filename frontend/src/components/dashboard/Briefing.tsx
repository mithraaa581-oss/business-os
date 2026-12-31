import type { Fact } from '@/types/api'
import { formatMoney, formatNumber } from '@/utils/format'

export function Briefing({ facts, currency }: { facts: Fact[]; currency: string }) {
  return (
    <section aria-label="Daily briefing" className="overflow-hidden rounded-xl border bg-card">
      <dl className="-mt-px -ml-px grid grid-cols-2 xl:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))]">
        {facts.map((fact) => (
          <div key={fact.label} className="border-t border-l px-4 py-4 sm:px-6">
            <dt className="text-sm text-muted-foreground">{fact.label}</dt>
            <dd className="mt-1 text-xl font-semibold tabular-nums">
              {fact.format === 'money'
                ? formatMoney(fact.value, currency)
                : formatNumber(fact.value)}
            </dd>
            <dd className="text-sm text-muted-foreground">{fact.detail}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
