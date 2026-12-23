import { Routes, Route } from 'react-router-dom'
import { Box } from '@mui/material'
import Layout from './components/Layout'
import Dashboard from './components/Dashboard'
import Functions from './components/Functions'
import FunctionDetail from './components/FunctionDetail'
import Optimize from './components/Optimize'
import TestPools from './components/TestPools'
import PoolPage from './components/PoolPage'
import Insights from './components/Insights'
import Team from './components/Team'
import Settings from './components/Settings'

function App() {
  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/functions" element={<Functions />} />
          <Route path="/functions/:id" element={<FunctionDetail />} />
          <Route path="/optimize" element={<Optimize />} />
          <Route path="/test-pools" element={<TestPools />} />
          <Route path="/test-pools/:name" element={<PoolPage />} />
          <Route path="/insights" element={<Insights />} />
          <Route path="/team" element={<Team />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </Layout>
    </Box>
  )
}

export default App
