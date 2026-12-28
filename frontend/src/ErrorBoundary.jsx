import React from 'react';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, errorMessage: '' };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, errorMessage: error?.message || 'Unexpected UI error.' };
  }

  componentDidCatch(error, info) {
    console.error('MarketProbe ErrorBoundary caught:', error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div style={{
          minHeight: '100vh', display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center', padding: 24,
          background: '#090e1a', color: '#e2e8f0', textAlign: 'center',
        }}>
          <h2 style={{ marginBottom: 8 }}>Something went wrong</h2>
          <p style={{ color: '#94a3b8', maxWidth: 420, marginBottom: 20 }}>
            {this.state.errorMessage}
          </p>
          <button
            onClick={() => window.location.reload()}
            style={{
              padding: '10px 18px', borderRadius: 8, border: 'none',
              background: '#0284c7', color: '#fff', cursor: 'pointer', fontWeight: 600,
            }}
          >
            Reload Application
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}
