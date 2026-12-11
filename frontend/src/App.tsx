import { Activity, ArrowUpRight, BarChart3, Database, FlaskConical, LayoutDashboard, ListOrdered, PanelLeft, ScanLine, Workflow } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { useApi } from './api'
import type { Readiness } from './contracts'
import Overview from './pages/Overview'
import { PageHeading } from './ui'

const Scheduler = lazy(() => import('./pages/Scheduler'))
const Benchmarks = lazy(() => import('./pages/Benchmarks'))
const Registry = lazy(() => import('./pages/Registry'))
const Lineage = lazy(() => import('./pages/Lineage'))
const Monitoring = lazy(() => import('./pages/Monitoring'))
const Demo = lazy(() => import('./pages/Demo'))

const navigation = [
  { name: 'Overview', to: '/', icon: LayoutDashboard },
  { name: 'Test Scheduler', to: '/scheduler', icon: ListOrdered },
  { name: 'Benchmark Explorer', to: '/benchmarks', icon: BarChart3 },
  { name: 'Model Registry', to: '/registry', icon: FlaskConical },
  { name: 'Data Lineage', to: '/lineage', icon: Workflow },
  { name: 'Monitoring', to: '/monitoring', icon: Activity },
]

export function App() {
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const mobileToggle = useRef<HTMLButtonElement>(null)
  const primarySidebar = useRef<HTMLElement>(null)
  const mainContent = useRef<HTMLElement>(null)
  const readiness = useApi<Readiness>('/health/ready', true)
  const status = readiness.data?.status
  const demo = readiness.data?.mode === 'demo'
  const statusLabel = readiness.error ? 'API offline' : status === 'ready' ? 'System ready'
    : status === 'degraded' ? 'Artifacts unavailable' : 'Checking API'
  const current = navigation.find((item) => item.to === location.pathname)
  useEffect(() => {
    document.title = current ? `${current.name} · ParikshakAI` : 'ParikshakAI'
  }, [current])

  useEffect(() => {
    if (!menuOpen) return
    const sidebar = primarySidebar.current
    const links = sidebar?.querySelectorAll<HTMLAnchorElement>('a')
    const first = links?.[0]
    const last = links?.[links.length - 1]
    sidebar?.querySelector<HTMLElement>('nav [aria-current="page"]')?.focus()
    if (!sidebar?.contains(document.activeElement)) first?.focus()
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false)
        requestAnimationFrame(() => mobileToggle.current?.focus())
      }
      if (event.key === 'Tab' && event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last?.focus()
      }
      if (event.key === 'Tab' && !event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first?.focus()
      }
    }
    const desktop = window.matchMedia('(min-width: 721px)')
    const closeOnDesktop = () => { if (desktop.matches) setMenuOpen(false) }
    desktop.addEventListener('change', closeOnDesktop)
    document.addEventListener('keydown', close)
    return () => {
      desktop.removeEventListener('change', closeOnDesktop)
      document.removeEventListener('keydown', close)
    }
  }, [menuOpen])

  function followNavigation() {
    if (!menuOpen) return
    setMenuOpen(false)
    requestAnimationFrame(() => mainContent.current?.focus())
  }

  return <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}`}>
    <a href="#main-content" className="skip-link" tabIndex={menuOpen ? -1 : undefined}>Skip to content</a>
    <button className={`overlay ${menuOpen ? 'visible' : ''}`} type="button"
      aria-label="Close navigation" tabIndex={-1} onClick={() => {
        setMenuOpen(false)
        requestAnimationFrame(() => mobileToggle.current?.focus())
      }} />
    <aside className={`sidebar ${menuOpen ? 'open' : ''}`} id="primary-sidebar" ref={primarySidebar}>
      <Link className="brand" to="/" onClick={followNavigation} aria-label="ParikshakAI home">
        <span className="brand-mark"><ScanLine size={17} strokeWidth={1.8} aria-hidden="true" /></span>
        <div className="brand-copy"><strong>ParikshakAI</strong></div>
      </Link>
      <nav aria-label="Primary navigation">
        {navigation.map(({ to, name, icon: Icon }) =>
          <NavLink key={to} to={to} end={to === '/'} onClick={followNavigation}
            title={name} aria-label={name}><Icon size={16} strokeWidth={1.7} aria-hidden="true" /><span>{name}</span></NavLink>)}
      </nav>
      <div className="sidebar-footer">
        <Database size={16} aria-hidden="true" /><span>Local workspace</span>
      </div>
    </aside>
    <div className="workspace" inert={menuOpen}>
      <header className="topbar">
        <div className="workspace-header">
          <button type="button" className="button secondary icon-button desktop-toggle"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-controls="primary-sidebar" aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>
            <PanelLeft size={18} aria-hidden="true" />
          </button>
          <button type="button" className="button secondary icon-button mobile-toggle" ref={mobileToggle}
            aria-label={menuOpen ? 'Close menu' : 'Open menu'} aria-controls="primary-sidebar"
            aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
            <PanelLeft size={18} aria-hidden="true" />
          </button>
          <span className="breadcrumb">{current?.name || 'Workspace'}</span>
        </div>
        <button type="button" title="Refresh readiness" onClick={readiness.retry}
          className={`status-chip ${status === 'ready' ? 'success' : status === 'degraded' || readiness.error ? 'warning' : ''}`}>
          <i aria-hidden="true" />{statusLabel}
        </button>
      </header>
      <main ref={mainContent} id="main-content" tabIndex={-1} className="content" key={location.pathname}>
        {demo && <p className="status-chip demo-indicator">Offline demo · Generated fixture</p>}
        <Suspense fallback={<div className="loading" role="status">Loading page…</div>}>
          <Routes>
            <Route path="/" element={demo ? <Demo view="overview" /> : <Overview readiness={readiness} />} />
            <Route path="/scheduler" element={demo ? <Demo view="scheduler" /> : <Scheduler />} />
            <Route path="/benchmarks" element={demo ? <Demo view="benchmarks" /> : <Benchmarks />} />
            <Route path="/registry" element={demo ? <Demo view="registry" /> : <Registry />} />
            <Route path="/lineage" element={demo ? <Demo view="lineage" /> : <Lineage />} />
            <Route path="/monitoring" element={demo ? <Demo view="monitoring" /> : <Monitoring />} />
            <Route path="*" element={<>
              <PageHeading title="Page not found" description="Go back to the workspace overview." />
              <Link className="button secondary" to="/">Overview <ArrowUpRight size={15} /></Link>
            </>} />
          </Routes>
        </Suspense>
      </main>
    </div>
  </div>
}
