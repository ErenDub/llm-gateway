import { Component, type ReactNode } from 'react'

import { ErrorState } from '@/components/states/ErrorState'

interface Props {
  children: ReactNode
}

interface State {
  failed: boolean
  error: unknown
}

/** Show an error message instead of a blank screen when a page fails to render. */
export class RouteErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, error: null }

  static getDerivedStateFromError(error: unknown): State {
    return { failed: true, error }
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children
    return (
      <ErrorState
        error={this.state.error}
        title="Something went wrong on this page"
        retryLabel="Reload page"
        onRetry={() => window.location.reload()}
      />
    )
  }
}
