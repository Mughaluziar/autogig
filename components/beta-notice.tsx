/** One line on every public page: what is and is not real during the beta. Signed-in money pages have their own banner. */
export function BetaNotice() {
  return (
    <p role="note" data-testid="beta-notice" className="border-b bg-warning/10 px-4 py-1.5 text-center text-xs text-muted-foreground">
      Beta: no real money moves and online payments are off. Protection, early pay, investing and crypto are simulated; cards and lending are not available yet.
    </p>
  );
}
