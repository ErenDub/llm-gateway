import { Navigate, Route, Routes } from 'react-router'

import { AppLayout } from '@/components/AppLayout'
import { KeysPage } from '@/pages/KeysPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { PlaygroundPage } from '@/pages/PlaygroundPage'
import { UsagePage } from '@/pages/UsagePage'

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
