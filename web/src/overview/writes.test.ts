import { expect, test } from "vitest";
import type { Client } from "../api/client";
import { FakeServer, board } from "../test/harness";
import { makeCard } from "../test/factory";
import { countWrites } from "./writes";

function setup() {
  const server = new FakeServer([board("alpha")], [makeCard({ id: "task-0001", revision: 1 })]);
  server.comments["task-0001"] = [
    {
      id: "c1",
      kind: "question",
      answers: null,
      author: "agent:a",
      created: "2026-01-01T00:00:00Z",
      text: "?",
    },
  ];
  let writes = 0;
  const client: Client = countWrites(server.client, () => {
    writes += 1;
  });
  return { server, client, writes: () => writes };
}

test("each successful save, move, comment and answer counts once", async () => {
  const { client, writes } = setup();
  await client.editCard("alpha", "task-0001", { revision: 1, title: "New" });
  expect(writes()).toBe(1);
  await client.moveCard("alpha", "task-0001", "propose", 2);
  expect(writes()).toBe(2);
  await client.addComment("alpha", "task-0001", "a comment");
  expect(writes()).toBe(3);
  await client.addComment("alpha", "task-0001", "Use files.", "c1");
  expect(writes()).toBe(4);
});

test("a refused write and any read count nothing, and answers pass through unchanged", async () => {
  const { server, client, writes } = setup();
  server.failNext("addComment", { ok: false, kind: "refused", status: 400, error: "too long" });
  expect(await client.addComment("alpha", "task-0001", "x")).toEqual({
    ok: false,
    kind: "refused",
    status: 400,
    error: "too long",
  });
  await client.moveCard("alpha", "task-0001", "propose", 99);
  await client.listCards("alpha");
  await client.getCard("alpha", "task-0001");
  await client.listComments("alpha", "task-0001");
  expect(writes()).toBe(0);
});
