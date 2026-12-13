import { Navigate, Route, Routes } from 'react-router'

import { AppLayout } from '@/ui/AppLayout'
import { KeysPage } from '@/pages/keys'
import { NotFoundPage } from '@/pages/notFound'
import { PlaygroundPage } from '@/pages/playground'
import { UsagePage } from '@/pages/usage'

function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/playground" replace />} />
        <Route path="keys" element={<KeysPage />} />
        <Route path="playground" element={<PlaygroundPage />} />
        <Route path="usage" element={<UsagePage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

export default App
