/** The pattern every card id matches; an entry of `depends_on` that does not is unreadable. */
export const CARD_ID = /^[a-z]{4}-[0-9]{4,}$/;

/** The number after the hyphen of a card id such as `task-0042`, compared as an integer. */
export function cardNumber(id: string): number {
  const hyphen = id.indexOf("-");
  return Number.parseInt(hyphen < 0 ? id : id.slice(hyphen + 1), 10);
}

/** The API's list order: ascending card number, whatever the four-letter prefix. */
export function compareCardIds(a: string, b: string): number {
  const difference = cardNumber(a) - cardNumber(b);
  if (difference !== 0 && !Number.isNaN(difference)) return difference;
  return a < b ? -1 : a > b ? 1 : 0;
}

export function sortedIds(ids: Iterable<string>): string[] {
  return [...ids].sort(compareCardIds);
}
