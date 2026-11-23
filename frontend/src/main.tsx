import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import '@fontsource-variable/source-serif-4';
import './styles.css';
import { AskPage } from './ask/AskPage';
import { AdminPage } from './admin/AdminPage';

// Two routes only; nginx serves index.html for both (SPA fallback).
const isAdmin = window.location.pathname.replace(/\/+$/, '').startsWith('/admin');
document.title = isAdmin ? 'Panel de administración · Consulta al artículo' : 'Consulta al artículo';

createRoot(document.getElementById('root')!).render(<StrictMode>{isAdmin ? <AdminPage /> : <AskPage />}</StrictMode>);
