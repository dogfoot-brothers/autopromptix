import React from 'react'
import { Alert, Button } from '@mui/material'

/** Keeps the menu usable when a page breaks, or when its file is gone after an update. */
class ErrorBoundary extends React.Component<{ children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <Alert
        severity="error"
        action={
          <Button color="inherit" size="small" onClick={() => window.location.reload()}>
            Reload
          </Button>
        }
      >
        This page could not be shown. If the server was just updated, reloading fixes it.
      </Alert>
    )
  }
}

export default ErrorBoundary
