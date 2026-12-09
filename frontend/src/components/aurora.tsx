/** Slow-moving blue light behind the glass panels. Pure CSS (.aurora in globals.css); still when the
 *  visitor asks for reduced motion. */
export function Aurora() {
  return (
    <div aria-hidden className="aurora">
      <div className="aurora-blob" />
      <div className="aurora-blob" />
      <div className="aurora-blob" />
      <div className="aurora-blob" />
    </div>
  );
}
