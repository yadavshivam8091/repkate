import { dirname } from "path";
import { fileURLToPath } from "url";
import { FlatCompat } from "@eslint/eslintrc";

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const compat = new FlatCompat({
  baseDirectory: __dirname,
});

const eslintConfig = [
  ...compat.extends("next/core-web-vitals", "next/typescript"),
  {
    ignores: [
      "node_modules/**",
      ".next/**",
      "out/**",
      "build/**",
      "next-env.d.ts",
    ],
  },
  // ── Surface boundary: workflow-app/ and features/ never import each other.
  // The FE twin of the backend's import-linter contracts — the separation that
  // lets the app surface move to its own subdomain/deploy without a rewrite.
  {
    files: ["workflow-app/**/*.{ts,tsx}", "app/(workflow-app)/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["@/features/*", "@/features"],
              message:
                "workflow-app is a separate surface: import shared code from @/components/ui or @/lib, never @/features.",
            },
          ],
        },
      ],
    },
  },
  {
    files: ["features/**/*.{ts,tsx}", "app/(dashboard)/**/*.{ts,tsx}", "app/(ops)/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["@/workflow-app/*", "@/workflow-app"],
              message:
                "The platform never imports the app surface. Shared mounting knowledge lives in @/lib/app-urls.",
            },
          ],
        },
      ],
    },
  },
];

export default eslintConfig;
