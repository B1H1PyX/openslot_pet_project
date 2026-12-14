import { Navigate } from 'react-router-dom'

/** SPA v1 mounts /app; marketing stays Jinja. */
export function RootRedirect() {
  return <Navigate to="/app" replace />
}
