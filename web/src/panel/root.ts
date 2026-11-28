import { useState } from "react";

/**
 * The element the card panel is drawn into: `#panel-root` of the page, which lies outside the part
 * of the page made inert while a panel is open. Made when the page has none (in a test page, say).
 */
export function usePanelRoot(): HTMLElement {
  const [root] = useState(() => {
    const found = document.getElementById("panel-root");
    if (found !== null) return found;
    const made = document.createElement("div");
    made.id = "panel-root";
    document.body.append(made);
    return made;
  });
  return root;
}
