import { Component, ErrorInfo, ReactNode } from 'react';
import { translate } from '../i18n';
import { useAppStore } from '../stores/useAppStore';

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  error: Error | null;
  errorInfo: ErrorInfo | null;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
    error: null,
    errorInfo: null
  };

  public static getDerivedStateFromError(error: Error): State {
    // Update state so the next render will show the fallback UI.
    return { hasError: true, error, errorInfo: null };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Uncaught error:", error, errorInfo);
    this.setState({ errorInfo });
  }

  public render() {
    if (this.state.hasError) {
      const locale = useAppStore.getState().locale;
      return (
        <div className="p-8 bg-red-50 text-red-900 h-screen overflow-auto">
          <h1 className="text-2xl font-bold mb-4">
            {translate(locale, 'errorBoundary.title')}
          </h1>
          <p className="font-mono bg-white p-4 rounded border border-red-200 mb-4">
            {this.state.error?.toString()}
          </p>
          <details className="whitespace-pre-wrap font-mono text-xs text-gray-600">
            {this.state.errorInfo?.componentStack}
          </details>
          <button 
            onClick={() => window.location.reload()}
            className="mt-6 px-4 py-2 bg-red-600 text-white rounded hover:bg-red-700"
          >
            {translate(locale, 'errorBoundary.reload')}
          </button>
        </div>
      );
    }

    return this.props.children;
  }
}
