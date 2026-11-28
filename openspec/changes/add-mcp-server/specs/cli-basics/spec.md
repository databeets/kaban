# Spec Delta

## ADDED Requirements

### Requirement: MCP command
Besides the commands the other requirements of this spec list, the client SHALL have the command `mcp`, which serves the Model Context Protocol as the `mcp-server` spec says, and `kaban --help` SHALL name it on standard output. `kaban mcp` with `--json` SHALL exit 2 without a request and with nothing on standard output.

#### Scenario: Help names the MCP command
- **WHEN** the checker runs `kaban --help`
- **THEN** the exit code is 0 and standard output contains `mcp`

#### Scenario: No JSON output mode for MCP
- **GIVEN** a stand-in on port `Q` records every request it receives
- **WHEN** the checker runs `kaban mcp --json --board alpha --url http://127.0.0.1:Q`, with standard input kept open
- **THEN** the exit code is 2 within five seconds, standard output is empty, and the stand-in has received no request

### Requirement: MCP help
`kaban mcp --help` SHALL exit 0 without reading standard input and print on standard output a help that names `--all-boards`, `KABAN_CARD` and `KABAN_RUN`.

#### Scenario: Help for the MCP command
- **WHEN** the checker runs `kaban mcp --help`
- **THEN** the exit code is 0 and standard output contains `--all-boards`, `KABAN_CARD` and `KABAN_RUN`
