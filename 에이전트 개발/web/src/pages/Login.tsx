import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { EXPIRED_NOTICE_KEY, saveSession } from '../lib/auth'
import type { Role } from '../lib/types'

export function Login({ onLogin }: { onLogin: () => void }) {
  const nav = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice] = useState(() => {
    const n = sessionStorage.getItem(EXPIRED_NOTICE_KEY)
    sessionStorage.removeItem(EXPIRED_NOTICE_KEY)
    return n
  })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const r = await api<{ access_token: string; role: Role; username: string; expires_in: number }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      })
      saveSession({ token: r.access_token, role: r.role, username: r.username, expiresAt: Date.now() + r.expires_in * 1000 })
      onLogin()
      nav('/')
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? '아이디나 비밀번호가 맞지 않습니다.' : err instanceof Error ? err.message : '로그인하지 못했습니다.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit} aria-labelledby="login-title">
        <h1 id="login-title" className="title">보행 관제실</h1>
        {notice && <p className="err" role="alert">{notice}</p>}
        <label>
          아이디
          <input autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
        </label>
        <label>
          비밀번호
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        {error && <p className="err" role="alert">{error}</p>}
        <button className="btn primary" type="submit" disabled={busy}>
          로그인
        </button>
      </form>
    </main>
  )
}
