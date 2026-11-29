import type { ApiResult, Client } from "../api/client";

/**
 * The client with its successful writes counted: what the card panel over the overview writes
 * through, so that the overview behind it is read again after each save, move, comment or answer.
 * Answers reach the caller exactly as before.
 */
export function countWrites(client: Client, onWrite: () => void): Client {
  function counted<T>(result: ApiResult<T>): ApiResult<T> {
    if (result.ok) onWrite();
    return result;
  }
  return {
    ...client,
    moveCard: (board, id, lane, revision) =>
      client.moveCard(board, id, lane, revision).then(counted),
    editCard: (board, id, fields) => client.editCard(board, id, fields).then(counted),
    addComment: (board, id, text, answers) =>
      client.addComment(board, id, text, answers).then(counted),
  };
}
