// The switch for the Lit Instrument look. Off unless the owner asks for it: `?look=lit` turns it on and `?look=current`
// turns it off, and the choice is remembered. Anything else leaves the current choice alone.
export type Look = "current" | "lit";

export const LOOK_KEY = "egx-look";

/** Pure: a valid URL request wins, then a valid stored choice, then off. */
export function resolveLook(search: string, stored: string | null): Look {
  const asked = new URLSearchParams(search).get("look");
  if (asked === "lit" || asked === "current") return asked;
  return stored === "lit" ? "lit" : "current";
}

function readStored(): string | null {
  try {
    return localStorage.getItem(LOOK_KEY);
  } catch {
    return null;
  }
}

/** Reads the switch and marks the document. With the look off the attribute is absent, so no lit rule can match. */
export function applyLook(root: HTMLElement = document.documentElement): Look {
  const asked = new URLSearchParams(window.location.search).get("look");
  const look = resolveLook(window.location.search, readStored());
  if (look === "lit") root.setAttribute("data-look", "lit");
  else root.removeAttribute("data-look");
  if (asked === "lit" || asked === "current") {
    try { localStorage.setItem(LOOK_KEY, look); } catch { /* storage may be blocked; the choice still applies */ }
  }
  return look;
}
