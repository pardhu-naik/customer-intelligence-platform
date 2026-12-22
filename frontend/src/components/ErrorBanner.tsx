interface ErrorBannerProps {
  message: string;
  onRetry?: () => void;
}

export function ErrorBanner({ message, onRetry }: ErrorBannerProps) {
  return (
    <div className="banner banner-error" role="alert">
      <strong>Error:</strong> {message}
      {onRetry && (
        <button
          type="button"
          className="btn"
          style={{ marginLeft: 12 }}
          onClick={onRetry}
        >
          Retry
        </button>
      )}
    </div>
  );
}
