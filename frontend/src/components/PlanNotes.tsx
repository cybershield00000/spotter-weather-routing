import type { PlanResponse } from '../types/api'

export default function PlanNotes({ plan }: { plan: PlanResponse }) {
  return (
    <details className="plan-notes">
      <summary>Data sources and planning notes</summary>
      <p>
        Route risk uses the forecast at each checkpoint&apos;s estimated arrival time.
        The heatmap reports coverage for its selected hour separately.
      </p>
      {plan.warnings.length > 0 && (
        <ul>
          {plan.warnings.map((warning) => <li key={warning}>{warning}</li>)}
        </ul>
      )}
    </details>
  )
}
