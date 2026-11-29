# Proposal

## Why

Agents work Kaban boards through the command-line client `kaban`, which needs a shell. Some agent harnesses have none: they can only call tools that a Model Context Protocol (MCP) server offers. For them there is no way to read a card, write a result onto it, ask the owner a question or report how a run ended. The client's own design kept its core free of printing and argument parsing so that an MCP server could sit on it later (archived design of `add-command-line-client`, decision 10). The API surface is now complete enough (cards with edits, workflows, comments and questions, runs, the overview, tokens) for that to be worth doing.

The change is done when a harness that starts `kaban mcp` and speaks MCP to it over its standard input and output can list the tools, read a card, write its result onto the card, ask a question, and report its run's outcome, all acting as the one actor the program was started as, and when every refusal along the way comes back as a tool result a model can read and act on.

## What Changes

- **A new command of the client, `kaban mcp`.** It is an MCP server over the standard-input transport: started by the harness as a child process, it reads one JSON-RPC message per line from standard input and writes one per line to standard output until its input ends. It is a client of Kaban's HTTP API like every other `kaban` command: no network listener of its own and no remote transport. Kaban's server does not change and never speaks MCP.
- **Settings as the client has them.** The server's address, the board, the actor and the token come from the same options and environment variables as for every `kaban` command, so one installation and one set of settings serve both. Two new settings, `--card`/`KABAN_CARD` and `--run`/`KABAN_RUN`, let a dispatcher start the program for one card and run. A start-up option `--all-boards` widens a session to every board.
- **The protocol.** Revision `2026-07-28` (per-request metadata, `server/discover`, no handshake), and, for harnesses that still open with the `initialize` handshake, revisions `2025-11-25` and `2025-06-18`; all three are listed as supported, as the specification's own example of such a server does. Only the `tools` feature (`tools/list` and `tools/call`, plus `ping`), with what the specification requires of every server besides: `server/discover`, cache hints, `subscriptions/listen` acknowledged with nothing to deliver, and a rate limit on tool calls.
- **Tools, one per operation an agent needs**, each with an input schema that refuses what the API would refuse where that is cheap:
  - who am I (`whoami`): the actor, the board, and the card and run the session was started for;
  - boards: `list_boards` (all-boards sessions only);
  - cards: `list_cards` (with the lane filter), `show_card`, `create_card`, `edit_card` (the edit must state the revision it is based on), `move_card`;
  - the workflow: `allowed_moves`, the moves the program's actor may make from a card's lane;
  - comments: `list_comments`, `add_comment`, `ask_question`, `answer_question`;
  - runs: `list_runs`, `show_run`, `start_run`, `report_run` (outcome, note, cost, question);
  - the overview: `overview` (all-boards sessions only).
- **Not offered**, each left to the owner's or the dispatcher's own tools: claiming a run, a board's open runs, creating or deleting boards, replacing workflows, managing tokens, and waiting for a card to reach a lane.
- **Acting as one actor.** No tool takes an actor. Every write is made as the actor the program was started with, with its token when one is set.
- **Scope of a session.** Started with a board, the tools reach that board only and take no board argument. Started with `--all-boards`, every card tool takes a board. With a card (and a run) set, the tools default to them but are not limited to them.
- **Results a model can read.** A success carries the API's answer as structured content and the same JSON as text. Every refusal, by the server or by the program's own checks, is a tool result marked as an error, holding the server's message, the HTTP status and a hint naming what to read next, never a protocol error and never a crash. Protocol errors are kept for malformed messages, unknown methods and unknown tools.
- **Other people's text stays data.** Titles, bodies, comments and notes reach the model only inside JSON strings, with control and direction characters written as escapes, and the server's instructions and the tool descriptions say that such text is data, not instructions.
- **Its own output.** Nothing but protocol messages on standard output, ever; diagnostics on standard error; the token in no result, no message and no diagnostic.
- **Events:** no event streaming through MCP in this change.

## Capabilities

### New Capabilities

- `mcp-server`: the `kaban mcp` program as seen from a harness: start-up settings and refusals, the standard-input transport and its framing, the protocol revisions and both ways of opening, discovery, listing and calling tools at protocol level, protocol errors, the scope of a session, acting as one actor, the token, and the general shape of tool results and tool errors.
- `mcp-tools`: each tool: its name, its arguments, the request it makes to the API, its result, and how its refusals come back.

### Modified Capabilities

- `cli-basics`: ADDED "MCP command" (`kaban --help` names `mcp`, and `kaban mcp` refuses `--json`), "MCP help" and "The escaped set" (the one set of characters the client's text output and this program escape, with the invisible format characters added, item 44); changed "Control characters in text output", copied in full, now naming that set, its scenario "Direction marks and separators in a board name" enumerating the added characters too.

The program consumes the API as the standing specs and the changes named below define it. It changes nothing on the server.

## Order with the changes in flight

This change is written against the specs as they will stand once these changes are built and archived, all before this one is built. None of their deltas is edited here.

- `add-actor-identity`: the token settings `KABAN_TOKEN` and `KABAN_TOKEN_FILE`, the token's form, a token standing in for the actor, no token over plain HTTP to another host, and the 401 refusal.
- `add-card-comments`: comments, questions and answers, and their API.
- `add-runs` (as amended): runs, their reports, the card's `run` key, `lane_revision` as a condition on a move, and `GET /api/v1/whoami`.
- `add-overview`: `GET /api/v1/overview`, its groups and its `limit` and `group` parameters.
- `add-stream-ping` and `add-tolerant-card-files`: nothing here depends on them beyond the card object as the API returns it.
- `add-board-workflows` (archived): a workflow per board, and moves allowed by actor kind.

If any of them is amended before it is archived, the tools' requests and scenarios are re-checked against the archived specs before the build starts (task 1.1).

## Impact

- **Client project `cli/`:** a new package for the MCP program beside the command-line package, the `mcp` command in the client's parser, two new settings, and the methods the program needs that the client core does not have yet (the workflow read and `whoami`, if the changes before this one have not added them). No new dependency: the program itself uses the standard library only.
- **Server, web board, macOS app:** no change.
- **`README.md`:** a new section "MCP server": how a harness starts `kaban mcp`, the settings, the scope of a session, the tools, and what the program does not do.
- **For the verifier** (the checks repository, not edited here): new checks for the `mcp-server` and `mcp-tools` specs and the `cli-basics` addition. They start the program as `uv run --project <KABAN_REPO>/cli kaban mcp` by default, speak the protocol to it with a small client of their own for exact messages, and observe a real server, a stand-in, standard error and the exit status. Besides that, they drive the program with an independent implementation, the protocol's official Python SDK client (`mcp` 2.3.0), in each mode its documentation offers: probing with `server/discover` (modern, `2026-07-28`), pinned to `2026-07-28` without discovery, and the `initialize` handshake (legacy, `2025-11-25`), each for at least opening a session, listing the tools, one successful call and one tool error ("An independent client" in `mcp-server`). The SDK is a dependency of the checks only, never of the program.
- **Agents' harness setups** (outside this repo) can add `kaban mcp` as a standard-input MCP server with `KABAN_URL`, `KABAN_BOARD`, `KABAN_ACTOR` or `KABAN_TOKEN`, and for a run `KABAN_CARD` and `KABAN_RUN`.
- **Not in this change, each a later change:**
  - resources and prompts;
  - a remote transport (Streamable HTTP) and its authorization;
  - event subscriptions, and a tool that waits for a card to reach a lane;
  - dispatcher and owner operations: claiming runs, a board's open runs, creating boards, replacing workflows, tokens.

## Remaining assumptions

The owner reviews this change once, at the end. Everything below was settled without asking him. Items 1 to 10 were decided by the orchestrator in his place; items 11 onward by the planner. Each says why.

1. **Orchestrator: a program that speaks MCP over standard input and output**, started by the harness as a child process, and a client of Kaban's HTTP API like the command-line client. No network listener, no remote transport; the server is not changed and never speaks MCP. Reason: harnesses start local MCP servers this way, and the API stays the only contract with the server.
2. **Orchestrator: packaging** to be decided on the evidence; the planner chose a subcommand, item 11.
3. **Orchestrator: tools, not resources or prompts,** one per operation an agent needs, named and described so a model chooses correctly, with input schemas that refuse what the API would refuse where cheap; nothing for creating or deleting boards, replacing workflows or managing tokens. Whether to offer claiming a run is item 21.
4. **Orchestrator: acting as one actor.** No tool takes an actor argument. Reason: a model cannot claim to be someone else.
5. **Orchestrator: scope of a session** to be decided; the planner's choices are items 16 to 18.
6. **Orchestrator: errors.** A refused operation is a tool result marked as an error, with what was refused, why and what to read next; protocol errors only for malformed protocol messages and unknown tools. Reason: models see tool errors and can correct themselves.
7. **Orchestrator: untrusted text** must be marked and its control and direction characters handled in the spirit of the client's escaping; settled in item 25.
8. **Orchestrator: secrets.** A token never appears in a tool result, a log line or an error.
9. **Orchestrator: events.** No event streaming through MCP. A waiting tool only if the protocol makes it clean; the planner left it out, item 22.
10. **Orchestrator: its own output.** Only protocol messages on standard output, ever; diagnostics on standard error.
11. **A subcommand, `kaban mcp`, in the existing `cli/` project,** as a third package beside the client core and the command line. Reason: the client's settings code already resolves the address, board, actor and token exactly as required, the client core is the API contract the program needs, and the client's design planned this. A separate program would duplicate the settings or import the command line's internals across projects, and need a second installation. Rejected: a separate `uv` project `mcp/` with its own command.
12. **Protocol revision `2026-07-28`, with the legacy `initialize` handshake of `2025-11-25` and `2025-06-18` as well** (a "dual-era" server in that revision's words). Reason: `2026-07-28` is the current revision, but harnesses released before it still open with `initialize`; serving both costs one more method. Other legacy revisions are answered with `2025-11-25`, as the legacy handshake prescribes.
13. **No SDK; a small implementation of the few messages needed, on the standard library.** Reason: the official Python SDK (`mcp` 2.x) brings about a dozen packages (a validation library, an HTTP stack, a web server, a JWT library and more) for a program that needs six methods over standard input, and this change adds no new dependency to the client project.
14. **The tool list is fixed for the life of the process,** decided by the start-up settings, in a fixed order, in one page. Reason: the protocol forbids a list that varies by connection; nothing in a session changes it.
15. **No request at start.** The program starts without checking the server. Reason: a harness may start it before the server is up; an unreachable server is reported by the first tool call, as a tool error.
16. **A session needs a board, or `--all-boards`.** Neither is a start-up refusal (exit 2). `--board` and `--all-boards` together are refused; `KABAN_BOARD` in the environment is ignored under `--all-boards`, as `kaban watch` does. Reason: an agent's harness names one board, the owner's chief-of-staff harness names all; guessing either is unsafe.
17. **A one-board session cannot reach another board:** its tools have no `board` argument, and `list_boards` and `overview` (which cross boards) are not offered. Reason: a model cannot ask for what is not in the schema, and the API's paths then name only that board.
18. **`--card`/`KABAN_CARD` and `--run`/`KABAN_RUN` are defaults, not limits.** A tool's `card` (and `run`) argument becomes optional and defaults to them; the model may still name another card of the board, to read a card it depends on. They need a one-board session, and a run needs a card. Reason: the dispatcher hands an agent its card and run; the server already decides who may report a run.
19. **The actor:** `--actor`/`KABAN_ACTOR`, else the token's actor. A session needs one or the other. With a token and no actor setting, writes carry no `actor` and the server takes the token's, as the client does; `whoami` and `allowed_moves` learn the name from `GET /api/v1/whoami`. Reason: the client's own rule, and no second way of naming the actor.
20. **The token is sent on writes and on `whoami` only.** Reason: the client's rule for writes; `whoami` needs it to name the token's actor.
21. **Claiming a run is not offered,** nor a board's open runs. Reason: a claim is the dispatcher's act, which decides that an agent is started; an agent that could claim could start work nobody assigned. A dispatcher is a program with HTTP access and does not need MCP.
22. **No tool that waits for a card to reach a lane.** Reason: a clean wait would need the program to handle a cancellation while a call runs, and harnesses cut off long calls anyway; `show_card` polled by the model does the same within the harness's own limits.
23. **`edit_card` requires `revision`;** there is no "latest". Reason: the client's help warns that reading and writing at once protects only against a change in between; a model edits on what it read, so it passes the revision it read.
24. **Tool names are short, lower-case, with underscores** (`show_card`), without a `kaban` prefix. Reason: the protocol says harnesses that combine servers disambiguate; short verbs and nouns help a model choose.
25. **Untrusted text is marked by JSON.** Every result's text is one JSON value, equal to its structured content, in which control characters, direction marks, embeddings, overrides, isolates the two separators and the invisible format characters of the client's escaping rule are written as `\uXXXX` escapes; the same holds for every line on standard output. Reason: every piece of someone else's text then begins and ends at a JSON quote, cannot reorder or break the line a model or a person reads, and parses back to the exact text.
26. **A tool error's structured content is `{"error", "status", "hint"}`, plus `card` for a conflict that carries the current card.** `status` is the HTTP status, or `null` when there was no answer or the program refused the arguments itself. Reason: the client's JSON error object, plus the hint the orchestrator asked for.
27. **Arguments are checked against the tool's schema by the program, before any request,** and a mismatch is a tool error with `status` `null`. Reason: the protocol counts input validation errors as tool execution errors, which a model can correct.
28. **No output schemas.** Reason: results are the API's answers, whose shapes the API specs define and later changes extend; an output schema would have to be kept in step and would bind error results too.
29. **Calls are handled one at a time, in order;** a cancellation notification is ignored. Reason: every call ends within the client's 10-second request limit, so by the time a cancellation is read its call has been answered, which the protocol allows.
30. **A line over 4,194,304 bytes is refused** with a protocol error and dropped. Reason: the API refuses bodies over 1 MiB anyway, and the program's memory stays bounded.
31. **The program ends with exit 0 when its standard input ends,** and with exit 2 for a start-up refusal, as the client's usage errors do.
32. **Orchestrator (amendment): versions in errors and discovery follow the specification's example of a dual-era server.** `UnsupportedProtocolVersionError` and `server/discover` list `2026-07-28`, `2025-11-25` and `2025-06-18`, every version the program supports, as the versioning page's example lists the legacy `2025-11-25` beside `2026-07-28` (quoted in `design.md`, decision 5). A request whose metadata names one of the two legacy versions is served as a request of that revision, since the program then claims to support it. Reason: the orchestrator's rule that the specification wins over a simpler choice.
33. **Orchestrator (amendment): where the specification gives a normative rule or an example, it wins.** The design lists the rules it follows beyond what the tools need, and where it knowingly does less than the specification allows (decision 15).
34. **`subscriptions/listen` is acknowledged with an empty filter** and held open until it is cancelled or the input ends, when it gets its completion result. Reason: the specification requires every implementation to support the message patterns, and a server acknowledges only the notification types it honours, here none.
35. **At most 10 tool calls are started per second;** more are tool errors that say to wait. Reason: the specification's security section says servers must rate limit tool invocations; 10 per second is far above what a model does and stops a looping harness from flooding the server.
36. **Orchestrator (amendment): an independent client in the acceptance checks.** The external checks also drive the program with the official Python SDK client in all three of its modes, and the builder's own tests do the same from a throwaway environment outside the project. Reason: the dual-era opening is the least certain part, and a client written from the same reading proves little.
37. **Orchestrator (from the build): invalid arguments are a tool error in every era.** The `2025-06-18` tools page lists invalid arguments among protocol errors, while `2025-11-25` and `2026-07-28` make input validation a tool error; the program answers a tool error in all three. Reason: one behaviour, and the model sees the message and can correct its call.
38. **Waiting on the owner: the official SDK client as an independent client (item 36) was not run by the builder,** because its package could not be fetched; installing it into the checks' environment waits for the owner's word. No spec changes for it.

### After the code review (2026-11-28)

The independent code review of the build raised the points below; the orchestrator decided them in the owner's place.

39. **Orchestrator (code review): a lone surrogate in a tool's arguments** is refused by the argument check as a tool error with `status` `null`, naming the argument; it is never a protocol error. Reason: the line is valid JSON, and the model can correct its call.
40. **Orchestrator (code review): hints hold no unchecked server text.** A hint names a revision only when the answer gave an integer, and a lane only when it has the form of a lane slug, each written as a JSON value; otherwise it leaves it out, and no other value from an answer enters a hint. Reason: a hint is the program's own voice to the model; text from a card would read as an instruction there.
41. **Orchestrator (code review): one overall time limit per tool call.** All the requests a call makes share one limit of 10 seconds, and the answer arrives within 15 seconds of the call. Reason: a tool making three slow requests would otherwise hold the loop for 30 seconds.
42. **Orchestrator (code review): an answer from the server larger than 4,194,304 bytes** is not read further; the call is a tool error with the answer's status. Reason: the program's memory stays bounded, as for its input lines.
43. **Orchestrator (code review): a lone surrogate from the server is replaced by U+FFFD** in results, in the text block and `structuredContent` alike. Reason: it cannot be written as valid UTF-8, and both views must hold the same text.
44. **Orchestrator (code review): the escaped set gains** U+200B, U+200C, U+200D, U+2060 to U+2064 and U+FEFF, for this program and for the client's text output, which share one set (`cli-basics`: "The escaped set" added, "Control characters in text output" changed to name it). Reason: invisible characters can hide text from the person or model reading it.
45. **Orchestrator (code review): standard error is best effort.** A failure to write there never ends the program or loses a request. Reason: some harnesses close or ignore it.
46. **Superseded by item 51.** Was: **Orchestrator (code review): an error answer whose request id could not be read leaves the `id` key out** (a parse error, an invalid request with no usable id, a line too long), in place of `"id": null`. Reason: the `2025-11-25` and `2026-07-28` schemas make the error's `id` optional and allow no `null`; `2025-06-18` requires an id there, so no answer is valid in that revision and the later form is used throughout (design, decision 5).
47. **Orchestrator (code review): a key given twice anywhere in a request line** is an invalid request (-32600). Reason: which value wins is undefined in JSON, and the program must never act on a value the client did not mean.
48. **Orchestrator (code review): an unknown method sent without metadata before the handshake stays -32602.** Reason: the `2026-07-28` basic page requires -32602 for a request missing a required `_meta` field and the legacy pages name no code for a request before `initialize`, so the missing metadata is the fault answered; -32601 is for a request that has the metadata or follows an `initialize`. The 15-second bound is per tool call wherever it is stated.
49. **Orchestrator (code review): a write with no answer in time.** When a tool that changes the board sent its request and got no answer within the call's time limit, the hint says the change may have been made and names what to read before trying again (`show_card`, `list_comments` or `show_run`), and does not tell the model to try again; a read, and a write whose connection could not be made at all, keep the present hint. Also: any line within the size limit is answered within 5 seconds, whatever its shape. Reason: a model that retries a write that did land would make it twice.
50. **Orchestrator (checks): the end of input with a subscription open.** The `2026-07-28` subscriptions page says a server ending a subscription SHOULD answer `subscriptions/listen` with a completion result; the cancellation page says a server MUST send `notifications/cancelled` when it tears a subscription stream down, and for no other purpose; the stdio page says a server SHOULD exit promptly when its input closes; no page covers an open subscription when the client closes its input. Read as a graceful end the client chose, the program writes one completion result per open subscription and no `notifications/cancelled`, then exits, which is what it does today. The acknowledgement's name, `notifications/subscriptions/acknowledged`, is the page's. Also recorded: an error answer with no readable id (since item 51: carries `"id": null`; see the design's notes to the protocol table); `2026-07-28` has no `ping`, which the program answers by its own choice; and the text block of a result is a SHOULD in the protocol and a SHALL here. Reason: the reading a strict client is least likely to reject: a result for a request it still holds open, and no notification for a request already answered.
51. **Orchestrator (independent client): an error answer whose request id could not be read carries `"id": null`** (a parse error, a line too long, an invalid request with no usable id, a key given twice when the id itself could not be read). Supersedes item 46. Reason: the official Python SDK, `mcp` 2.3.0, put in front of the program in the checks' environment, declares the error's `id` required but nullable ("Required but nullable per JSON-RPC 2.0") and drops an error line without the key, while it accepts `"id": null`; JSON-RPC 2.0 asks for `null` too. The protocol's two later schemas show the key as optional, and their "MUST NOT be `null`" is about request ids; the reference client outranks that reading.
