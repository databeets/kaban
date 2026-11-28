# Spec Delta

## Purpose

Lets the owner use the web board against a server that checks who writes: the page asks for his access token when a write is refused for the lack of one, keeps it in this browser, sends it with every write and never shows it again. Against a server without identity it looks and works as before. In the scenarios of this spec, the app is served by a Kaban server with board `alpha`, card `<a>` in `Inbox`, and, when "identity is on", a tokens file in which `kaban-server token add owner` created `<O>` and `kaban-server token add dispatcher` created `<D>`. `<X>` is a token of the right form that the server does not know. The browser has never opened the app unless a scenario says otherwise.

## ADDED Requirements

### Requirement: Nothing new without identity
While the page holds no token and no write has been refused with 401, it SHALL show no control or text about access tokens and SHALL send no `Authorization` header.

#### Scenario: Server without identity
- **GIVEN** identity is off
- **WHEN** the user opens `/boards/alpha` and moves `<a>` to `Propose`
- **THEN** the move succeeds, the move request has no `Authorization` header, and the page shows no control named `Access token`

### Requirement: Asked for when a write is refused
When the API answers a write with 401, the app SHALL undo the change as for any refused write, add a notice saying that changes need an access token, and open the in-page `Access token` dialog with keyboard focus in its field `Token`. It SHALL NOT repeat the write by itself. From then on, the top bar SHALL have a control named `Access token` that opens the dialog.

#### Scenario: First move on a server with identity
- **GIVEN** identity is on
- **WHEN** the user opens `/boards/alpha` and moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again, the Notices region holds text containing `access token`, and a dialog named `Access token` is open with keyboard focus in the field `Token`
- **AND** the API received exactly one move request, and no browser dialog opened

#### Scenario: The control stays available
- **GIVEN** the user's move was refused with 401 and the user closed the `Access token` dialog with `Cancel`
- **WHEN** the user activates the top bar's `Access token` control
- **THEN** the `Access token` dialog opens

### Requirement: Saving a token
The dialog SHALL have the field `Token` (its characters hidden as typed) and the controls `Save token` and `Cancel`. `Save token` SHALL accept the field's text, without leading and trailing whitespace, only when it has the token form of the `access-tokens` spec. It SHALL then keep the token and close the dialog. Otherwise it SHALL show a message at the field that contains `kaban_` and keep nothing.

#### Scenario: Save and repeat the move
- **GIVEN** identity is on and the user's move of `<a>` to `Propose` was refused, so the `Access token` dialog is open
- **WHEN** the user pastes `<O>` with a trailing space into `Token`, activates `Save token`, and moves `<a>` to `Propose` again
- **THEN** the dialog closes, the second move request carries the header `Authorization: Bearer <O>`, and `<a>` is shown in `Propose`

#### Scenario: Not a token
- **GIVEN** the `Access token` dialog is open
- **WHEN** the user types `my-password` into `Token` and activates `Save token`
- **THEN** the dialog stays open with a message at `Token` containing `kaban_`, and no value in this origin's local storage contains `my-password`

#### Scenario: The field hides what is typed
- **GIVEN** the `Access token` dialog is open
- **WHEN** the user types into `Token`
- **THEN** the field is a password-type input, so its characters are not shown

### Requirement: The token is sent on writes only
While the page holds a token, it SHALL send the header `Authorization: Bearer <token>` on every POST, PATCH and PUT to the API, and SHALL send no `Authorization` header on any read.

#### Scenario: Create and edit carry the token
- **GIVEN** identity is on and the page holds `<O>`
- **WHEN** the user adds a card titled `Plain` and then changes the `Goal` of `<a>` in its card panel and activates `Save`
- **THEN** the create and the `PATCH` requests each carry `Authorization: Bearer <O>`, and the API answers them 201 and 200

#### Scenario: Reads carry no token
- **GIVEN** the page holds `<O>`
- **WHEN** the user reloads `/boards/alpha` and opens the card panel of `<a>`
- **THEN** none of the page's `GET` requests to `/api/v1/` carries an `Authorization` header

### Requirement: Remembered in this browser
A saved token SHALL be kept in this origin's local storage under the key `kaban.accessToken` and used after a reload without asking again. If the browser refuses site storage, the token SHALL be kept for the open page only, and the dialog SHALL say that it will not be remembered.

#### Scenario: Kept across a reload
- **GIVEN** identity is on and the user saved `<O>`
- **WHEN** the user reloads `/boards/alpha` and moves `<a>` to `Propose`
- **THEN** the move request carries `Authorization: Bearer <O>`, the move succeeds, and no dialog opens

#### Scenario: Storage refused
- **GIVEN** identity is on and the browser refuses all site storage
- **WHEN** the user's first move is refused, the user saves `<O>`, and moves `<a>` to `Propose` again
- **THEN** the dialog said, before saving, that the token will not be remembered, and the second move succeeds
- **AND** after a reload, the next move is refused with 401 and the dialog opens again

### Requirement: The saved token is never shown
The page SHALL NOT show a saved token again, in whole or in part. When a token is saved, the dialog SHALL say so, offer `Save token` to replace it and `Forget token` to remove it, and show the field `Token` empty.

#### Scenario: Dialog after saving
- **GIVEN** the page holds `<O>`
- **WHEN** the user opens the `Access token` dialog
- **THEN** the dialog shows text containing `saved`, a control named `Forget token`, and the field `Token` empty
- **AND** neither the page's text nor any attribute value in the page contains `<O>` or its 64 hexadecimal characters

### Requirement: Replace or forget the token
`Save token` with a new token SHALL replace the saved one. `Forget token` SHALL remove the token from the page and from local storage, so that later writes carry no `Authorization` header.

#### Scenario: Replace a token
- **GIVEN** identity is on and the page holds `<D>`
- **WHEN** the user opens the `Access token` dialog, saves `<O>`, and moves `<a>` to `Propose`
- **THEN** the move request carries `Authorization: Bearer <O>`

#### Scenario: Forget a token
- **GIVEN** identity is on and the page holds `<O>`
- **WHEN** the user opens the `Access token` dialog, activates `Forget token`, and moves `<a>` to `Propose`
- **THEN** the key `kaban.accessToken` is absent from this origin's local storage, the move request has no `Authorization` header, and the move is refused and undone

### Requirement: A saved token refused
When the API answers a write that carried the saved token with 401, the app SHALL undo the change, add a notice saying that the server refused the saved access token, and open the `Access token` dialog. It SHALL keep the saved token until the user replaces or forgets it.

#### Scenario: Token removed on the server
- **GIVEN** identity is on and the page holds `<X>`
- **WHEN** the user moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again, the Notices region holds text containing `refused`, and the `Access token` dialog is open
