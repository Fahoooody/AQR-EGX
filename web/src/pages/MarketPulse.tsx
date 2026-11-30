import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { day, num } from "../lib";
import { BCard, BHead } from "../shell/Bento";
import { Empty, ErrorBox, Loading, Section } from "../ui";

export function MarketPulse({ openSecurity }: { openSecurity: (isin: string) => void }) {
  const query = useQuery({ queryKey: ["market-pulse"], queryFn: api.marketPulse, retry: false });
  if (query.isLoading) return <Loading what="Checking retained EGX histories" />;
  if (query.error) return <ErrorBox error={query.error} onRetry={() => void query.refetch()} />;
  const pulse = query.data?.data;
  if (!pulse?.observed_date) {
    return <Empty title="No comparable EGX records" icon="doc">The current snapshot has no usable dated EGX histories.</Empty>;
  }

  return (
    <>
      <p className="ob-muted">
        Latest date in the retained EGX histories: <strong>{day(pulse.observed_date)}</strong>.
        {" "}{pulse.with_history} of {pulse.equities} equities have usable history in this snapshot.
      </p>
      <div className="ob-grid">
        {([["Advancing", pulse.advancing, "green"], ["Declining", pulse.declining, "copper"],
           ["Unchanged", pulse.unchanged, "graph"]] as const).map(([label, count, tone]) => (
          <BCard key={label} tone={tone} span="aq-span-4" title={label}>
            <BHead title={label} />
            <div className="aq-fig-l">{pulse.breadth_coverage ? num(count, 0) : "—"}</div>
          </BCard>
        ))}
      </div>
      <p className="ob-muted">
        {pulse.previous_observed_date
          ? `Close comparison with ${day(pulse.previous_observed_date)} covers ${pulse.breadth_coverage} of ${pulse.equities} equities.`
          : "A second observed date is needed for a close comparison."}
        {" "}These counts compare reported closes. Split and other corporate-action adjustments are unverified and can
        affect the reported moves. Missing rows remain outside the counts.
      </p>
      <Section title="Unusual volume" id="md-unusual-volume">
        <p className="ob-muted">
          At least {num(pulse.volume_threshold, 0)}× the median of the prior {pulse.baseline_count} observed market dates.
          {" "}{pulse.volume_coverage} of {pulse.equities} equities had enough volume data. Volume is in reported shares.
          Splits and other capital changes can affect the comparison.
        </p>
        {!pulse.volume_coverage ? <p>Insufficient comparable volume history.</p>
          : !pulse.unusual_count ? <p>No covered equity reached the threshold.</p>
          : <>
              <p>{pulse.unusual_count} equities reached the threshold. Showing {pulse.unusual.length}.</p>
              <div className="ob-list">
                {pulse.unusual.map((row) => (
                  <div className="ob-row ob-between ob-wrap ob-li" key={row.isin}>
                    <button type="button" className="ob-link-btn" onClick={() => openSecurity(row.isin)}>{row.ticker}</button>
                    <span>{num(row.multiple, 2)}× · {num(row.volume, 0)} shares vs {num(row.median_volume, 0)} median</span>
                  </div>
                ))}
              </div>
            </>}
      </Section>
    </>
  );
}
