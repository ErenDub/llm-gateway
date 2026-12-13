interface ChartLegendProps {
  items: { label: string; color: string }[]
  /** Keeps its space without being seen or read out. */
  hidden: boolean
}

export function ChartLegend({ items, hidden }: ChartLegendProps) {
  return (
    <ul
      aria-hidden={hidden}
      className={`flex justify-end gap-4 pb-2 text-xs text-muted-foreground ${hidden ? 'invisible' : ''}`}
    >
      {items.map(({ label, color }) => (
        <li key={label} className="flex items-center gap-1.5">
          <span
            aria-hidden
            className="size-2.5 rounded-xs"
            style={{ backgroundColor: color }}
          />
          {label}
        </li>
      ))}
    </ul>
  )
}
