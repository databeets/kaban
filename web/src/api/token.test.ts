// @vitest-environment-options {"url": "http://127.0.0.1:3000/"}
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { madeUpToken } from "../test/tokens";
import {
  TOKEN_STORAGE_KEY,
  forgetToken,
  getToken,
  isToken,
  saveToken,
  storageWorks,
} from "./token";

beforeEach(() => {
  forgetToken();
});

describe("with working storage", () => {
  test("save, read, replace and forget", () => {
    expect(getToken()).toBeNull();
    const first = madeUpToken();
    saveToken(first);
    expect(getToken()).toBe(first);
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(first);
    const second = madeUpToken();
    saveToken(second);
    expect(getToken()).toBe(second);
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe(second);
    forgetToken();
    expect(getToken()).toBeNull();
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
    expect(storageWorks()).toBe(true);
  });

  test("a saved token is read after a reload, from storage alone", () => {
    const token = madeUpToken();
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    expect(getToken()).toBe(token);
  });

  test("a stored value without the token form is not a token, and nothing else is saved", () => {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, "my-password");
    expect(getToken()).toBeNull();
    saveToken("my-password");
    expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBe("my-password");
    window.localStorage.clear();
    saveToken("my-password");
    expect(window.localStorage.length).toBe(0);
  });

  test("the form", () => {
    const token = madeUpToken();
    expect(isToken(token)).toBe(true);
    expect(isToken(` ${token}`)).toBe(false);
    expect(isToken(token.toUpperCase())).toBe(false);
    expect(isToken(token.slice(0, -1))).toBe(false);
    expect(isToken(`${token}0`)).toBe(false);
  });
});

describe("with storage that throws on every call", () => {
  beforeEach(() => {
    const refuse = () => {
      throw new DOMException("refused", "SecurityError");
    };
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(refuse);
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(refuse);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    forgetToken();
  });

  test("the token is kept for the page only, and can be replaced and forgotten", () => {
    expect(storageWorks()).toBe(false);
    expect(getToken()).toBeNull();
    const first = madeUpToken();
    saveToken(first);
    expect(getToken()).toBe(first);
    const second = madeUpToken();
    saveToken(second);
    expect(getToken()).toBe(second);
    forgetToken();
    expect(getToken()).toBeNull();
  });
});

test("a refused save does not let an older stored token come back", () => {
  const older = madeUpToken();
  saveToken(older);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  const newer = madeUpToken();
  saveToken(newer);
  expect(getToken()).toBe(newer);
  expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
});

test("storage that reads but refuses writes does not work, and keeps no token", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  expect(storageWorks()).toBe(false);
  const token = madeUpToken();
  saveToken(token);
  expect(getToken()).toBe(token);
  expect(window.localStorage.getItem(TOKEN_STORAGE_KEY)).toBeNull();
  expect(window.localStorage.length).toBe(0);
});

test("the probe leaves nothing in storage", () => {
  expect(storageWorks()).toBe(true);
  expect(window.localStorage.length).toBe(0);
});
