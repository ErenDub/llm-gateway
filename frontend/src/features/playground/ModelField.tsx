import type { CatalogOut, Schema } from '@/api/client'
import type { useCatalog } from '@/api/queries'
import { ErrorState } from '@/components/states/ErrorState'
import { LoadingState } from '@/components/states/LoadingState'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

type Alias = Schema<'AliasOut'>

/** Deployment names are "<alias>.<name>"; the alias is already on screen. */
function fallbackChain({ name, deployments }: Alias): string {
  const prefix = `${name}.`
  return deployments
    .map((item) =>
      item.name.startsWith(prefix) ? item.name.slice(prefix.length) : item.name,
    )
    .join(' → ')
}

interface AliasSelectProps {
  aliases: CatalogOut['data']
  selected: Alias
  onSelect: (name: string) => void
}

function AliasSelect({ aliases, selected, onSelect }: AliasSelectProps) {
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor="playground-model">Model</Label>
      <Select value={selected.name} onValueChange={onSelect}>
        <SelectTrigger id="playground-model" className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {aliases.map((alias) => (
            <SelectItem key={alias.name} value={alias.name}>
              {alias.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="text-sm text-muted-foreground">
        <p>{selected.description}</p>
        <p className="mt-1">{fallbackChain(selected)}</p>
      </div>
    </div>
  )
}

interface ModelFieldProps {
  catalog: ReturnType<typeof useCatalog>
  selected: Alias | undefined
  onSelect: (name: string) => void
}

export function ModelField({ catalog, selected, onSelect }: ModelFieldProps) {
  const { data, error, isPending, refetch } = catalog

  if (isPending) {
    return <LoadingState variant="inline" label="Loading models…" />
  }
  // A failed background refetch keeps the list that is already loaded.
  if (!data) {
    return <ErrorState error={error} onRetry={() => void refetch()} />
  }
  if (!selected) {
    return <p className="text-sm text-muted-foreground">No model aliases</p>
  }
  return (
    <AliasSelect aliases={data.data} selected={selected} onSelect={onSelect} />
  )
}
