export function SampleBanner({ visible }) {
  if (!visible) return null;
  return (
    <div className="sample-banner" role="status">
      Sample data
    </div>
  );
}
