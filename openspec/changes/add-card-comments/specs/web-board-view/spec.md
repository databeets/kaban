# Spec Delta

## ADDED Requirements

### Requirement: Open question marker
A card whose `open_questions` is not empty SHALL show the text `Question` on its face, in Compact and in Comfortable, and its accessible description SHALL contain `open question`. A card with no open question SHALL show neither.

#### Scenario: Card with an open question
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and card `<b>` has only answered questions
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question` and its accessible description contains `open question`
- **AND** `<b>` shows no `Question` and its accessible description does not contain `open question`

#### Scenario: Marker in Comfortable
- **GIVEN** the density is Comfortable and card `<a>` on `alpha` has the open question `c1`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question`

### Requirement: Marker from the card list
The page SHALL take each card's `open_questions` from the card list it reads, and a card whose list entry lacks it SHALL count as having no open question.

#### Scenario: Marker after a reload
- **GIVEN** a client added a question to card `<a>` on `alpha` through the API while no page was open
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` shows `Question`, and the page sent no `GET` to `<a>`'s comments

#### Scenario: List entry without the comment keys
- **GIVEN** card `<a>` on `alpha` has the open question `c1`, and the API answers every `GET /api/v1/boards/alpha/cards` (the page reads the list more than once while a board opens) with the cards as they are, except that `<a>`'s entry has no `comment_count` and no `open_questions`
- **WHEN** the user opens `/boards/alpha`
- **THEN** `<a>` is shown, shows no `Question`, and its accessible description does not contain `open question`
