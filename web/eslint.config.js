import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist/", "coverage/", "node_modules/"] },
  js.configs.recommended,
  ...tseslint.configs.recommendedTypeChecked,
  reactHooks.configs.flat.recommended,
  {
    files: ["scripts/**/*.mjs", "vite.config.ts"],
    languageOptions: {
      globals: { process: "readonly", console: "readonly", fetch: "readonly", URL: "readonly" },
    },
  },
  {
    languageOptions: {
      parserOptions: {
        project: ["./tsconfig.app.json", "./tsconfig.node.json"],
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      // No browser dialogs or new windows (design decision 13).
      "no-restricted-globals": [
        "error",
        { name: "alert", message: "No browser dialogs: show it in the page." },
        { name: "confirm", message: "No browser dialogs: use the in-page confirmation." },
        { name: "prompt", message: "No browser dialogs: use a form." },
        { name: "open", message: "No new windows." },
      ],
      "no-restricted-properties": [
        "error",
        { object: "window", property: "alert", message: "No browser dialogs." },
        { object: "window", property: "confirm", message: "No browser dialogs." },
        { object: "window", property: "prompt", message: "No browser dialogs." },
        { object: "window", property: "open", message: "No new windows." },
        { object: "globalThis", property: "alert", message: "No browser dialogs." },
        { object: "globalThis", property: "confirm", message: "No browser dialogs." },
        { object: "globalThis", property: "prompt", message: "No browser dialogs." },
        { object: "globalThis", property: "open", message: "No new windows." },
      ],
      // The content security policy forbids inline styles and eval (design decision 20).
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='style']",
          message: "Inline styles are blocked by the content security policy: use a class.",
        },
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "Do not inject markup.",
        },
      ],
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
    },
  },
);
