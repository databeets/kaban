# web-access-token Specification

## Purpose

Lets the owner use the web board against a server that checks who writes: the page asks for his access token when a write is refused for the lack of one, keeps it in this browser, sends it with every write and never shows it again. Against a server without identity it looks and works as before. In the scenarios of this spec, the app is served by a Kaban server with board `alpha`, card `<a>` in `Inbox`, and, when "identity is on", a tokens file in which `kaban-server token add owner` created `<O>` and `kaban-server token add dispatcher` created `<D>`. `<X>` is a token of the right form that the server does not know. The browser has never opened the app, and opens it at `http://127.0.0.1:<port>`, `<port>` being the server's port, unless a scenario says otherwise.

## Requirements

### Requirement: Nothing new without identity
While the page holds no token and no write has been refused with 401, it SHALL show no control or text about access tokens and SHALL send no `Authorization` header.

#### Scenario: Server without identity
- **GIVEN** identity is off
- **WHEN** the user opens `/boards/alpha` and moves `<a>` to `Propose`
- **THEN** the move succeeds, the move request has no `Authorization` header, and the page shows no control named `Access token`

### Requirement: Asked for when a write is refused
When the API answers a write with 401, the app SHALL undo the change as for any refused write, add a notice saying that changes need an access token, and open the in-page `Access token` dialog with keyboard focus in its field `Token`, or, at an address where the page takes no token, on its link to `http://127.0.0.1:<port>`. It SHALL NOT repeat the write by itself. From then on, the top bar SHALL have a control named `Access token` that opens the dialog.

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
A saved token SHALL be kept in this origin's local storage under the key `kaban.accessToken` and used after a reload without asking again. If the browser refuses site storage, or lets it be read but refuses a write to it, the token SHALL be kept for the open page only, and the dialog SHALL say, before saving, that it will not be remembered.

#### Scenario: Kept across a reload
- **GIVEN** identity is on and the user saved `<O>`
- **WHEN** the user reloads `/boards/alpha` and moves `<a>` to `Propose`
- **THEN** the move request carries `Authorization: Bearer <O>`, the move succeeds, and no dialog opens

#### Scenario: Storage refused
- **GIVEN** identity is on and the browser refuses all site storage
- **WHEN** the user's first move is refused, the user saves `<O>`, and moves `<a>` to `Propose` again
- **THEN** the dialog said, before saving, that the token will not be remembered, and the second move succeeds
- **AND** after a reload, the next move is refused with 401 and the dialog opens again

#### Scenario: Storage that refuses writes
- **GIVEN** identity is on, and this origin's local storage can be read but every write to it throws (the checker makes `localStorage.setItem` throw a quota error before the page loads)
- **WHEN** the user's first move is refused and the `Access token` dialog opens
- **THEN** the dialog shows, before anything is saved, text saying that the token will not be remembered

### Requirement: Saved in this browser only when stored
The dialog SHALL say that a token is saved in this browser only when writing it to local storage succeeded. While the page holds a token that it could not write to storage, the dialog SHALL say that the token is kept for this page only and will not be remembered.

#### Scenario: No claim when the write was refused
- **GIVEN** identity is on, and this origin's local storage can be read but every write to it throws, as in "Storage that refuses writes"
- **WHEN** the user's first move is refused, the user saves `<O>` in the dialog, and then opens the `Access token` dialog again
- **THEN** the dialog shows no text containing `saved in this browser`, and shows text saying that the token will not be remembered
- **AND** this origin's local storage holds no key `kaban.accessToken`

### Requirement: Token only at 127.0.0.1 or over HTTPS
The page SHALL take, keep and send a token only when its own address has the host `127.0.0.1`; it MAY also do so when its address starts with `https://`. At any other address over plain HTTP, `localhost` included, its writes SHALL carry no `Authorization` header, and it SHALL NOT read a token kept in local storage.

#### Scenario: A stored token is not used at localhost
- **GIVEN** identity is on, and the checker has stored `<O>` under `kaban.accessToken` in the local storage of the origin `http://localhost:<port>`
- **WHEN** the user opens `http://localhost:<port>/boards/alpha` and moves `<a>` to `Propose`
- **THEN** the move request has no `Authorization` header, and `<a>` is shown in `Inbox` again

#### Scenario: The token is taken at 127.0.0.1
- **GIVEN** identity is on
- **WHEN** the user opens `http://127.0.0.1:<port>/boards/alpha`, moves `<a>` to `Propose`, and the move is refused
- **THEN** the `Access token` dialog offers the field `Token` and the control `Save token`, and holds no link to another address

### Requirement: Token dialog at another address
At an address where the page takes no token, the `Access token` dialog SHALL NOT offer the field `Token` or the control `Save token`. It SHALL say that the board must be opened at `http://127.0.0.1:<port>` to use a token, with the port of the page's own address, and that address SHALL be a link to the same page there, with the same path and query.

#### Scenario: Dialog at localhost
- **GIVEN** identity is on
- **WHEN** the user opens `http://localhost:<port>/boards/alpha` and moves `<a>` to `Propose`
- **THEN** `<a>` is shown in `Inbox` again, and a dialog named `Access token` is open with no field named `Token` and no control named `Save token`
- **AND** the dialog shows text containing `http://127.0.0.1:<port>` and a link whose target is exactly `http://127.0.0.1:<port>/boards/alpha`, which has keyboard focus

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
