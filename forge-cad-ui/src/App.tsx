import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppProvider } from './state/AppContext'
import { AppShell } from './components/AppShell'
import { ProjectsPage } from './pages/ProjectsPage'
import { ResourcesPage } from './pages/ResourcesPage'
import { WorkspacePage } from './pages/WorkspacePage'
import { OptionsPage } from './pages/OptionsPage'
import { VerificationPage } from './pages/VerificationPage'
import { HistoryPage } from './pages/HistoryPage'
import { GovernancePage } from './pages/GovernancePage'
import { RunLogPage } from './pages/RunLogPage'

export default function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/" element={<Navigate to="/projects" replace />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/resources" element={<ResourcesPage />} />
            <Route path="/workspace" element={<WorkspacePage />} />
            <Route path="/workspace/:projectId" element={<WorkspacePage />} />
            <Route path="/workspace/:projectId/:conversationId" element={<WorkspacePage />} />
            <Route path="/options" element={<OptionsPage />} />
            <Route path="/verification" element={<VerificationPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/governance" element={<GovernancePage />} />
            <Route path="/runlog" element={<RunLogPage />} />
            <Route path="*" element={<Navigate to="/projects" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AppProvider>
  )
}
