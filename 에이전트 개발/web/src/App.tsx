import { useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Layout } from './components/Layout'
import { loadSession } from './lib/auth'
import { DEMO } from './lib/env'
import { Control } from './pages/Control'
import { Login } from './pages/Login'
import { Logs } from './pages/Logs'
import { Model } from './pages/Model'
import { RobotDetail } from './pages/RobotDetail'

export function App() {
  const [session, setSession] = useState(loadSession)
  const canCommand = session?.role === 'admin'
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={DEMO ? <Navigate to="/" replace /> : <Login onLogin={() => setSession(loadSession())} />} />
        <Route
          path="*"
          element={
            session ? (
              <Layout session={session}>
                <Routes>
                  <Route path="/" element={<Control canCommand={canCommand} />} />
                  <Route path="/robots/:id" element={<RobotDetail canCommand={canCommand} />} />
                  <Route path="/logs" element={<Logs />} />
                  <Route path="/model" element={<Model />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Layout>
            ) : (
              <Navigate to="/login" replace />
            )
          }
        />
      </Routes>
    </BrowserRouter>
  )
}
