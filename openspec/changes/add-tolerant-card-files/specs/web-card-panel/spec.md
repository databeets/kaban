# Spec Delta

## MODIFIED Requirements

### Requirement: Card file changed by hand
When a save is refused with 409 and no `card`, the panel SHALL show the API's `error` text, keep every field as typed, and keep `Save` enabled.

#### Scenario: Hand-edited file
- **GIVEN** the panel for `<a>` has loaded, the user replaced `Goal` with `g2`, and a person then replaces the whole content of `<a>`'s card file on disk with the text `oops`, which is not a valid hand edit (`card-files`)
- **WHEN** the user activates `Save`
- **THEN** the API answers 409, the dialog shows that answer's `error` text, `Goal` holds `g2`, and `Save` is enabled
