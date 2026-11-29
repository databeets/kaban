import { accessTokenRefused } from "../api/client";
import type { AccessTokenRefused, ApiResult, Client } from "../api/client";

/**
 * The client with its writes watched for a 401. The caller gets the answer exactly as before and
 * undoes its change as for any refusal; `onRefused` runs after that, in a later task, so the shell
 * can add its notice and open the token dialog without any caller knowing. Nothing is repeated.
 */
export function watchAccessToken(
  client: Client,
  onRefused: (refusal: AccessTokenRefused) => void,
): Client {
  function watched<T>(result: ApiResult<T>): ApiResult<T> {
    if (!result.ok) {
      const refusal = accessTokenRefused(result);
      if (refusal !== null) {
        setTimeout(() => {
          onRefused(refusal);
        }, 0);
      }
    }
    return result;
  }
  return {
    listBoards: () => client.listBoards(),
    listCards: (board) => client.listCards(board),
    createBoard: (key, name) => client.createBoard(key, name).then(watched),
    deleteBoard: (key) => client.deleteBoard(key).then(watched),
    createCard: (board, fields) => client.createCard(board, fields).then(watched),
    getCard: (board, id) => client.getCard(board, id),
    getWorkflow: (board) => client.getWorkflow(board), // a read: never carries the token
    getOverview: () => client.getOverview(),
    moveCard: (board, id, lane, revision) =>
      client.moveCard(board, id, lane, revision).then(watched),
    editCard: (board, id, fields) => client.editCard(board, id, fields).then(watched),
    listComments: (board, id) => client.listComments(board, id),
    addComment: (board, id, text, answers) =>
      client.addComment(board, id, text, answers).then(watched),
    listRuns: (board, id) => client.listRuns(board, id),
  };
}
