# Spec Delta

## MODIFIED Requirements

### Requirement: A workflow file is sent whole
A workflow file SHALL be read as YAML in the form "Workflow file form" and "Plain scalars in a workflow file" of the `board-workflows` spec define, comments and flow style included, and its content SHALL be sent as the definition with every key and value as read, in the file's order, whether or not the client knows the key.

#### Scenario: Keys the client does not know are sent
- **GIVEN** a stand-in on port `Q` records every request it receives and answers `PUT /api/v1/boards/alpha/workflow` with 200 and the default workflow's definition, and a file holds the `factory` file's text followed by the lines `# limits`, `aging:`, `  approve: {stuck_after: "2d"}`, `nudges: {}` and `colour: Red`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow` equals that file parsed as YAML, with `aging`, `nudges` and `colour` and no trace of the comment

#### Scenario: Lane slugs are sent as written
- **GIVEN** the stand-in of "Keys the client does not know are sent", and a file holds the `document-review` file's text with `start: drafted` replaced by `start: Drafted`
- **WHEN** the checker runs `kaban workflow replace --workflow-file <that file> --board alpha --actor owner --url http://127.0.0.1:Q`
- **THEN** the exit code is 0 and the `PUT` body's `workflow.start` is `"Drafted"`
