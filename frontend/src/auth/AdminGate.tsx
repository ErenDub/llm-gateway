import { Loader2Icon } from 'lucide-react'
import { type FormEvent, type ReactNode, useState } from 'react'

import { ApiError, apiFetch, type CatalogOut } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

import { setAdminToken, useAdminToken, useAdminTokenRejected } from './adminToken'

function validationMessage(error: unknown): string {
  // Other errors can quote the request header, token included: never show them.
  if (!(error instanceof ApiError)) return 'Could not validate the token.'
  return error.status === 401 ? 'Invalid admin token' : error.message
}

function AdminTokenForm() {
  const rejected = useAdminTokenRejected()
  const [token, setToken] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const message =
    error ?? (rejected ? 'Your admin token is no longer valid.' : null)

  async function handleSubmit(event: FormEvent): Promise<void> {
    event.preventDefault()
    const candidate = token.trim()
    if (!candidate) return
    setPending(true)
    setError(null)
    try {
      await apiFetch<CatalogOut>('/admin/catalog', {
        auth: 'admin',
        adminToken: candidate,
      })
      setAdminToken(candidate)
    } catch (caught) {
      setError(validationMessage(caught))
      setPending(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="admin-token">Admin token</Label>
        <Input
          id="admin-token"
          type="password"
          autoComplete="off"
          autoFocus
          // No `value` prop: React would mirror the token into the DOM attribute.
          onChange={(event) => setToken(event.target.value)}
          aria-invalid={error !== null}
          aria-describedby="admin-token-hint"
        />
        {message && (
          <p role="alert" className="text-sm text-destructive">
            {message}
          </p>
        )}
      </div>
      <Button type="submit" disabled={pending || !token.trim()}>
        {pending && <Loader2Icon className="animate-spin" aria-hidden />}
        {pending ? 'Checking…' : 'Continue'}
      </Button>
      <p id="admin-token-hint" className="text-sm text-muted-foreground">
        Find ADMIN_TOKEN in your .env (make setup prints it)
      </p>
    </form>
  )
}

/** Render the app only once a valid admin token is saved. */
export function AdminGate({ children }: { children: ReactNode }) {
  const token = useAdminToken()
  if (token) return children

  return (
    <main className="flex min-h-svh items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>
            <h1>LLM Gateway Console</h1>
          </CardTitle>
        </CardHeader>
        <CardContent>
          <AdminTokenForm />
        </CardContent>
      </Card>
    </main>
  )
}
