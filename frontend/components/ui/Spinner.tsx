export function Spinner({ label }: { label?: string }) {
  return (
    <div className="loading-state" role="status">
      <span className="spinner" />
      {label && <p>{label}</p>}
    </div>
  );
}
