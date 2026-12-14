export function AttemptsCount({ count }: { count: number }) {
  if (count <= 1) return count
  return (
    <span className="font-medium text-amber-700 dark:text-amber-400">
      {count} · fallback
    </span>
  )
}
