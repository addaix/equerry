// Generate src/contract.ts (Zod schemas and their types) from the contract's one schema file.
// Run `npm run generate` after any change to equerry/schemas/equerry.schema.json;
// test/contract.test.mjs fails until you do.
import { jsonSchemaToZod } from 'json-schema-to-zod';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
export const SCHEMA = here('../../equerry/schemas/equerry.schema.json');
export const TARGET = here('../src/contract.ts');

const HEADER = `// The equerry desk contract as Zod schemas, generated from equerry/schemas/equerry.schema.json.
// Do not edit: run \`npm run generate\`. Each definition is a schema and a type of the same name.
// Writers validate with these; readers of the event log should not (unknown types and fields are skipped).
import { z } from "zod";
`;

// Every $ref a definition makes, so definitions are emitted after what they use.
const refsOf = (node, acc = new Set()) => {
  if (node && typeof node === 'object') {
    if (typeof node.$ref === 'string') acc.add(node.$ref.split('/').pop());
    for (const v of Object.values(node)) refsOf(v, acc);
  }
  return acc;
};

export function contractSource(schema = JSON.parse(fs.readFileSync(SCHEMA, 'utf8'))) {
  const defs = schema.$defs;
  const order = [];
  const seen = new Set();
  const visit = (name) => {
    if (seen.has(name)) return;
    seen.add(name);
    [...refsOf(defs[name])].sort().forEach(visit);
    order.push(name);
  };
  Object.keys(defs).sort().forEach(visit);
  // A local $ref becomes the name of the schema already emitted for it. A oneOf or anyOf becomes a
  // z.union, so its type is the union rather than `any` (json-schema-to-zod's default is
  // an untyped refinement); every oneOf here has disjoint branches (null versus object,
  // or distinct const discriminators), so union and oneOf accept the same documents.
  const parserOverride = (node) => {
    if (typeof node.$ref === 'string' && node.$ref.startsWith('#/$defs/')) return node.$ref.slice(8);
    // an anyOf is the same union: a document passes when one branch does
    const alt = Array.isArray(node.oneOf) ? 'oneOf' : Array.isArray(node.anyOf) ? 'anyOf' : null;
    if (alt) {
      const { [alt]: branches, ...rest } = node;
      const union = `z.union([${branches.map((m) => jsonSchemaToZod(m, { parserOverride })).join(', ')}])`;
      const hasOwnShape = rest.properties || rest.required || rest.allOf;
      return hasOwnShape ? `${jsonSchemaToZod(rest, { parserOverride })}.and(${union})` : union;
    }
    return undefined;
  };
  const body = order
    .map((name) => {
      const code = jsonSchemaToZod(defs[name], { parserOverride });
      return `export const ${name} = ${code};\nexport type ${name} = z.infer<typeof ${name}>;\n`;
    })
    .join('\n');
  return `${HEADER}\n${body}`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  fs.writeFileSync(TARGET, contractSource());
  console.log('wrote src/contract.ts');
}
