import { lazy, Suspense, useEffect } from 'react'
import { Route, Routes, useLocation } from 'react-router-dom'
import ErrorBoundary from './components/ErrorBoundary'
import Layout from './components/Layout'
import NotFound from './components/NotFound'
import { Loading } from './components/ui'

// Every page is a file of its own, so that the first one appears sooner.
const pages = {
  Dashboard: () => import('./components/Dashboard'),
  Functions: () => import('./components/Functions'),
  FunctionDetail: () => import('./components/FunctionDetail'),
  Optimize: () => import('./components/Optimize'),
  TestPools: () => import('./components/TestPools'),
  PoolPage: () => import('./components/PoolPage'),
  Insights: () => import('./components/Insights'),
  Monitoring: () => import('./components/Monitoring'),
  Usage: () => import('./components/Usage'),
  Team: () => import('./components/Team'),
  Settings: () => import('./components/Settings'),
}
const Dashboard = lazy(pages.Dashboard)
const Functions = lazy(pages.Functions)
const FunctionDetail = lazy(pages.FunctionDetail)
const Optimize = lazy(pages.Optimize)
const TestPools = lazy(pages.TestPools)
const PoolPage = lazy(pages.PoolPage)
const Insights = lazy(pages.Insights)
const Monitoring = lazy(pages.Monitoring)
const Usage = lazy(pages.Usage)
const Team = lazy(pages.Team)
const Settings = lazy(pages.Settings)

/** Fetches the other pages once this one is there: they open at once, and without a connection. */
const usePreload = () =>
  useEffect(() => {
    if (!import.meta.env.PROD) return
    const timer = setTimeout(
      () => Object.values(pages).forEach((load) => load().catch(() => undefined)),
      3000,
    )
    return () => clearTimeout(timer)
  }, [])

function App() {
  const { pathname } = useLocation()
  usePreload()

  return (
    <Layout>
      <ErrorBoundary key={pathname}>
        <Suspense fallback={<Loading />}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/functions" element={<Functions />} />
            <Route path="/functions/:id" element={<FunctionDetail />} />
            <Route path="/optimize" element={<Optimize />} />
            <Route path="/test-pools" element={<TestPools />} />
            <Route path="/test-pools/:name" element={<PoolPage />} />
            <Route path="/insights" element={<Insights />} />
            <Route path="/monitoring" element={<Monitoring />} />
            <Route path="/usage" element={<Usage />} />
            <Route path="/team" element={<Team />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </ErrorBoundary>
    </Layout>
  )
}

export default App
