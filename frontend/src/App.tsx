import { lazy, Suspense } from 'react'
import { Navigate, Outlet, Route, Routes } from 'react-router'

import { AppLayout } from '@/ui/AppLayout'
import { LoadingState } from '@/ui/LoadingState'
import { NotFoundPage } from '@/pages/notFound'

// Each page is its own chunk, fetched when its route is first opened.
const KeysPage = lazy(async () => ({
  default: (await import('@/pages/keys')).KeysPage,
}))
const PlaygroundPage = lazy(async () => ({
  default: (await import('@/pages/playground')).PlaygroundPage,
}))
const UsagePage = lazy(async () => ({
  default: (await import('@/pages/usage')).UsagePage,
}))

function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/playground" replace />} />
        <Route
          element={
            <Suspense fallback={<LoadingState />}>
              <Outlet />
            </Suspense>
          }
        >
          <Route path="keys" element={<KeysPage />} />
          <Route path="playground" element={<PlaygroundPage />} />
          <Route path="usage" element={<UsagePage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
