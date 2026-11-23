import { useState, type FormEvent } from 'react';
import { AlertTriangle, ArrowLeft, LogIn, LogOut } from 'lucide-react';
import { AuthError, adminGet, basicToken, clearAuth, loadAuth, saveAuth } from '../api/admin';
import { AppHeader } from '../ask/AskPage';
import { Dashboard } from './Dashboard';
import './admin.css';

const loadToken = () => {
  try {
    return loadAuth();
  } catch {
    return null;
  }
};

function LoginForm({ onLogin, notice }: { onLogin: (token: string) => void; notice: string | null }) {
  const [user, setUser] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(notice);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const token = basicToken(user, password);
    try {
      // Check the credentials before keeping them.
      await adminGet('/api/admin/summary', token);
      onLogin(token);
    } catch (err) {
      setError(err instanceof AuthError ? err.message : 'No se pudo conectar con el servidor. Intenta de nuevo.');
      setBusy(false);
    }
  };

  return (
    <main className="login-main">
      <form className="login" onSubmit={submit} noValidate>
        <h1>Panel de administración</h1>
        <p className="login-lede">Métricas de uso del agente. Solo para el equipo.</p>
        {error && (
          <p className="notice notice-error" role="alert">
            <AlertTriangle size={18} aria-hidden="true" />
            <span>{error}</span>
          </p>
        )}
        <label className="field">
          <span>Usuario</span>
          <input autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} required autoFocus />
        </label>
        <label className="field">
          <span>Contraseña</span>
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy || !user || !password}>
          <LogIn size={16} aria-hidden="true" /> {busy ? 'Verificando…' : 'Entrar'}
        </button>
      </form>
    </main>
  );
}

export function AdminPage() {
  const [token, setToken] = useState<string | null>(loadToken);
  const [notice, setNotice] = useState<string | null>(null);

  const logOut = (message: string | null) => {
    try {
      clearAuth();
    } catch {
      /* storage blocked: nothing was kept */
    }
    setNotice(message);
    setToken(null);
  };

  const logIn = (t: string) => {
    try {
      saveAuth(t);
    } catch {
      /* storage blocked: stay logged in for this page only */
    }
    setNotice(null);
    setToken(t);
  };

  return (
    <div className="page page-admin">
      <AppHeader>
        <a className="header-link" href="/" aria-label="Volver al chat">
          <ArrowLeft size={16} aria-hidden="true" /> <span>Volver al chat</span>
        </a>
        {token && (
          <button type="button" className="header-button" onClick={() => logOut(null)} aria-label="Cerrar sesión">
            <LogOut size={16} aria-hidden="true" /> <span>Cerrar sesión</span>
          </button>
        )}
      </AppHeader>
      {token ? (
        <Dashboard token={token} onAuthLost={() => logOut('Tu sesión expiró o la contraseña cambió. Vuelve a entrar.')} />
      ) : (
        <LoginForm key={notice ?? ''} onLogin={logIn} notice={notice} />
      )}
    </div>
  );
}
