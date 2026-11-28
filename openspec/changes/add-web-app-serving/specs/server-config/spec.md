# Spec Delta

## MODIFIED Requirements

### Requirement: API base path
Every API endpoint SHALL be served under the base path `/api/v1`. The API space is the path `/api` and every path beginning with `/api/`; a request there that matches no endpoint SHALL answer 404 with the JSON `{"error": ...}` body of the `cards` spec. Every other path is reserved for the web app: while `KABAN_WEB_DIR` is not set, any request to such a path SHALL answer 404 with that JSON body. Neither answer changes anything.

#### Scenario: Old root path is not the API
- **GIVEN** the server is running and `KABAN_WEB_DIR` is not set
- **WHEN** a client sends `GET /boards`
- **THEN** the response status is 404 and the body is a JSON object whose `error` is a non-empty string

#### Scenario: Web app paths are reserved
- **GIVEN** the server is running with `KABAN_WEB_DIR` not set, and board `factory` exists
- **WHEN** a client sends `GET /boards/factory`, and then `POST /boards` with `{"key": "other", "name": "Other", "actor": "owner"}`
- **THEN** both responses are 404 with a JSON `error` body
- **AND** `GET /api/v1/boards` lists no board `other`, and the data directory's `boards/` folder has the same entries as before

#### Scenario: Root without a web app folder
- **GIVEN** the server is running and `KABAN_WEB_DIR` is not set
- **WHEN** a client sends `GET /`
- **THEN** the response status is 404 with a JSON `error` body

#### Scenario: Unknown paths in the API space
- **GIVEN** the server is running
- **WHEN** a client sends `GET /api`, `GET /api/`, `GET /api/v1/nosuch` and `POST /api/nosuch` with `{"actor": "owner"}`
- **THEN** each response is 404 with a JSON `error` body

## ADDED Requirements

### Requirement: Web app folder setting
The environment variable `KABAN_WEB_DIR` SHALL name the folder of built web app files that the server answers requests outside the API space with, as the `web-app-serving` spec says. A relative value SHALL be resolved against the server's working directory. When the variable is not set, the server SHALL serve no web app.

#### Scenario: Configured web app folder
- **GIVEN** a folder `W` holds an `index.html` file with the text `kaban-test-index`, and `KABAN_WEB_DIR` names `W` by its absolute path
- **WHEN** the server is started and a client sends `GET /`
- **THEN** the response status is 200 and the body is exactly the bytes of `W/index.html`

#### Scenario: Relative web app folder
- **GIVEN** the server's working directory `D` holds `site/index.html`, and `KABAN_WEB_DIR` is `site`
- **WHEN** the server is started and a client sends `GET /`
- **THEN** the response status is 200 and the body is exactly the bytes of `D/site/index.html`

#### Scenario: No setting, no app
- **GIVEN** `KABAN_WEB_DIR` is not set and the working directory holds an `index.html` file
- **WHEN** the server is started and a client sends `GET /` and `GET /index.html`
- **THEN** both responses are 404 with a JSON `error` body

### Requirement: Invalid web app folder
When `KABAN_WEB_DIR` is set but empty, names nothing, names something that is not a folder, or names a folder without a regular file `index.html` (after following symbolic links that stay inside the folder), the server SHALL exit with a non-zero status without listening.

#### Scenario: Empty setting
- **GIVEN** `KABAN_WEB_DIR` is set to the empty string
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status and no `GET /api/v1/boards` on `127.0.0.1` at the configured port succeeds

#### Scenario: Folder does not exist
- **GIVEN** `KABAN_WEB_DIR` names a path where nothing exists
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening
- **AND** nothing has been created at that path

#### Scenario: Setting names a file
- **GIVEN** `KABAN_WEB_DIR` names a regular file
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Folder without index.html
- **GIVEN** `KABAN_WEB_DIR` names a folder that holds `assets/app.js` but no `index.html`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: index.html is a folder
- **GIVEN** `KABAN_WEB_DIR` names a folder in which `index.html` is itself a folder
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: index.html links outside the folder
- **GIVEN** `KABAN_WEB_DIR` names a folder whose `index.html` is a symbolic link to a regular file outside that folder
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

### Requirement: Web app folder apart from the data
When the folder named by `KABAN_WEB_DIR` and the data directory are the same folder, or one lies inside the other (after following symbolic links), the server SHALL exit with a non-zero status without listening.

#### Scenario: Same folder for web app and data
- **GIVEN** a folder `F` holds an `index.html` file, and both `KABAN_WEB_DIR` and `KABAN_DATA_DIR` name `F`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Data directory inside the web app folder
- **GIVEN** a folder `W` holds an `index.html` file, `KABAN_WEB_DIR` names `W` and `KABAN_DATA_DIR` names `W/data`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Web app folder inside the data directory
- **GIVEN** a data directory `F` holds `web/index.html`, `KABAN_DATA_DIR` names `F` and `KABAN_WEB_DIR` names `F/web`
- **WHEN** the server is started
- **THEN** the process exits with a non-zero status without listening

#### Scenario: Sibling folders are accepted
- **GIVEN** a folder `P` holds `web/index.html` and an empty folder `data`, `KABAN_WEB_DIR` names `P/web` and `KABAN_DATA_DIR` names `P/data`
- **WHEN** the server is started
- **THEN** `GET /api/v1/boards` answers 200 and `GET /` answers 200 with the bytes of `P/web/index.html`
