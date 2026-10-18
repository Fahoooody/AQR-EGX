/** Local anchors make the longer Simple View pages easy to scan and navigate. */
export function SimplePageNav({ links }: { links: [string, string][] }) {
  return <nav className="simple-page-nav" aria-label="On this page"><span>Jump to</span>{links.map(([id, title]) => <a key={id} href={`#${id}`}>{title}</a>)}</nav>;
}
