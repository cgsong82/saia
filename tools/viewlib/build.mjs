// Builds web/view-lang.js (the openui-lang parser with SAIA's component schema, for the browser)
// and web/view-guide.md (the guide agents read through chat_view_guide) from library.mjs.
import * as esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { library, PREAMBLE, RULES, EXAMPLE } from "./library.mjs";

const here = path.dirname(new URL(import.meta.url).pathname);
const web = path.resolve(here, "../../web");
const core = JSON.parse(fs.readFileSync(path.join(here, "node_modules/@openuidev/lang-core/package.json"), "utf8")).version;
const zodv = JSON.parse(fs.readFileSync(path.join(here, "node_modules/zod/package.json"), "utf8")).version;

const schema = library.toJSONSchema();
const entry = `import { createStreamingParser, createParser } from "@openuidev/lang-core";
window.SaiaLang = { createStreamingParser, createParser, schema: ${JSON.stringify(schema)} };`;
fs.writeFileSync(path.join(here, "entry.gen.mjs"), entry);
// lang-core imports all of zod, which brings forty-odd locale files; the parser needs only English messages.
const onlyEn = {
  name: "zod-en-only",
  setup(b) {
    b.onResolve({ filter: /locales\/index\.js$/ }, (a) => (a.importer.includes(`${path.sep}zod${path.sep}`) ? { path: path.join(here, "locales-shim.mjs") } : undefined));
  },
};
try {
  await esbuild.build({
    entryPoints: [path.join(here, "entry.gen.mjs")], bundle: true, format: "iife", minify: true, platform: "browser",
    external: ["@modelcontextprotocol/sdk"], plugins: [onlyEn], outfile: path.join(web, "view-lang.js"), legalComments: "none",
    banner: { js: `/* SAIA view language: @openuidev/lang-core ${core} (MIT, https://openui.com) and zod ${zodv} (MIT), built by tools/viewlib/build.mjs */` },
    logLevel: "warning",
  });
} finally {
  fs.unlinkSync(path.join(here, "entry.gen.mjs"));
}
// lang-core adds one general rule that mentions forms, which SAIA views do not have
const guide = library.prompt({ preamble: PREAMBLE, additionalRules: RULES, examples: [EXAMPLE] })
  .replace("(tables for comparisons, charts for trends, forms for input, etc.)", "(tables for exact values, charts for trends and comparisons)");
fs.writeFileSync(path.join(web, "view-guide.md"), `<!-- generated from tools/viewlib/library.mjs with @openuidev/lang-core ${core} by tools/viewlib/build.mjs -->\n${guide}\n`);
console.log("view-lang.js:", fs.statSync(path.join(web, "view-lang.js")).size, "bytes; view-guide.md:", guide.length, "characters");
