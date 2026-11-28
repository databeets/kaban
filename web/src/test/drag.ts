import { fireEvent } from "@testing-library/react";
import { CARD_MIME } from "../board/dnd";

export function makeDataTransfer(withType = true) {
  const store = new Map<string, string>();
  const dataTransfer = {
    types: [] as string[],
    effectAllowed: "uninitialized",
    dropEffect: "none",
    setData(type: string, value: string) {
      store.set(type, value);
      dataTransfer.types = [...store.keys()];
    },
    getData: (type: string) => store.get(type) ?? "",
  };
  if (withType) dataTransfer.setData(CARD_MIME, "placeholder");
  return dataTransfer;
}

/** Plays a drag of a card with synthetic events: start, over, drop, end. */
export function drag(
  source: HTMLElement,
  target: HTMLElement | null,
  options: { foreign?: boolean } = {},
) {
  const transfer = makeDataTransfer(false);
  if (options.foreign !== true) {
    fireEvent.dragStart(source, { dataTransfer: transfer });
  }
  if (target !== null) {
    fireEvent.dragEnter(target, { dataTransfer: transfer });
    fireEvent.dragOver(target, { dataTransfer: transfer });
    fireEvent.drop(target, { dataTransfer: transfer });
  }
  fireEvent.dragEnd(source, { dataTransfer: transfer });
}

/** Starts a drag and holds it over a target without releasing. */
export function dragOver(source: HTMLElement, target: HTMLElement) {
  const transfer = makeDataTransfer(false);
  fireEvent.dragStart(source, { dataTransfer: transfer });
  fireEvent.dragOver(target, { dataTransfer: transfer });
  return transfer;
}
