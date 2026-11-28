# Spec Delta

## ADDED Requirements

### Requirement: Hand edit emits card.updated
Each hand edit taken up (`card-files`, "Hand edits are taken up") that changes at least one value SHALL emit exactly one `card.updated` event with `actor` `"hand-edit"` and `fields` naming the changed fields, within 3 seconds of the change on disk, and before the answer to a request that took it up. Writing back fields a hand edit cannot change, and a change that alters no card value, SHALL emit none.

#### Scenario: Event for a hand edit
- **GIVEN** a subscriber is connected to the stream and card `<id>` in `inbox` on `alpha` is at revision 1 with title `Old` and body `First draft`
- **WHEN** a person changes its title to `New` and its body to `By hand.` in the file and saves, and no client sends a request
- **THEN** within 3 seconds of the save the subscriber receives one event with `kind` `"card.updated"`, `board` `"alpha"`, `card` `"<id>"`, `lane` `"inbox"`, `revision` 2, `fields` `["body", "title"]`, `key` `"<id>:updated:2"` and `actor` `"hand-edit"`, and no other event for that card

#### Scenario: Event before the answer that took it up
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha` is at revision 1
- **WHEN** a person changes the card's title in its file and saves, and a client at once sends `GET /api/v1/boards/alpha/cards/<id>` and gets `revision` 2
- **THEN** the subscriber receives the `card.updated` event with `revision` 2 and `actor` `"hand-edit"` within one second of that response

#### Scenario: Invalid hand edit emits nothing
- **GIVEN** a subscriber is connected to the stream and card `<id>` on `alpha` is at revision 1
- **WHEN** a person replaces the card file's whole content with the text `oops` and saves
- **THEN** the subscriber receives no event for that card within 5 seconds of the save
