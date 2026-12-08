import { isHttpUrl, stamp } from "../lib";
import type { TOfficialNoticeFeed } from "../schemas";
import { Note, Section } from "../ui";

const KINDS: Record<string, string> = {
  CLOSURE: "Market closure", REOPENING: "Market reopening", MARKET_HALT: "Market halt",
  SUSPENSION: "Security suspension", RESUMPTION: "Security resumption",
  HOURS_CHANGE: "Trading hours", RULE_CHANGE: "Rule change",
};

const STATES: Record<string, string> = {
  READ: "Read", PARTIAL: "Partial", REFUSED: "Refused", FAILED: "Failed",
  MISSING: "No retained check", STALE: "Stale",
};

export function OfficialNotices({ feed, isin }: { feed?: TOfficialNoticeFeed | null; isin?: string }) {
  const items = feed?.notices.filter((n) => isin === undefined || n.isin === isin) ?? [];
  return (
    <Section title={isin ? "Official notices for this security" : "Official market notices"} id={isin ? "md-sec-official" : "md-official"}>
      {!feed ? <p className="small">No official notice status was returned.</p> : <>
        <ul className="points small">{feed.sources.map((source) => (
          <li key={source.publisher}>
            {isHttpUrl(source.index_url)
              ? <a href={source.index_url} target="_blank" rel="noopener noreferrer">{source.publisher}</a>
              : <span>{source.publisher}</span>}
            {" · "}{STATES[source.state]}{source.checked_at ? ` · checked ${stamp(source.checked_at)}` : ""}
            {" · "}{source.detail}
            {source.last_notice_check && source.last_notice_check !== source.checked_at
              ? ` · last readable check ${stamp(source.last_notice_check)}` : ""}
          </li>
        ))}</ul>
        {feed.unreadable_batches || feed.conflicting_notices
          ? <Note tone="warn">Some notice evidence needs review. Unreadable batches: {feed.unreadable_batches}. Conflicting notices: {feed.conflicting_notices}.</Note>
          : null}
        {items.length ? <ul className="points">
          {items.map((n) => <li key={`${n.publisher}-${n.notice_id}`}>
            <strong>{KINDS[n.kind]} · <bdi dir="auto">{n.title}</bdi></strong>
            <div className="small">
              {isHttpUrl(n.source_url)
                ? <a href={n.source_url} target="_blank" rel="noopener noreferrer">{n.publisher} source</a>
                : <span>{n.publisher} source</span>}
              {n.isin ? ` · ${n.isin}` : " · Market"}
              {n.published_on ? ` · published ${n.published_on}` : " · publication date unavailable"}
              {" · checked "}{stamp(n.checked_at)}{" · recorded "}{stamp(n.recorded_at)}
              {n.revision > 1 ? ` · revision ${n.revision}` : ""}
              {n.replaces ? ` · corrects ${n.replaces}` : ""}
            </div>
            <div className="small">
              {n.effective_at ? `Effective ${n.effective_at}` : n.effective_on ? `Effective ${n.effective_on}` : "Effective date unavailable"}
              {n.ends_at ? ` · ends ${n.ends_at}` : ""}
            </div>
          </li>)}
        </ul> : <p className="small">{isin ? "No retained official notices for this security." : "No retained official notices."}</p>}
        <p className="tiny">These notices leave calendar and trading-rule verification in their existing review workflows.</p>
      </>}
    </Section>
  );
}
