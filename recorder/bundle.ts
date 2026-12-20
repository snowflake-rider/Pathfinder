// recorder/bundle.ts: builds the viewer page's script and style from ui/ and the pinned packages in bun.lock,
// in memory on each request (design doc › Viewer › Routes). Nothing is written to disk, so nothing goes stale.
import { join, resolve } from "node:path";

/** Bundled packages that ship no licence file of their own; ui/ keeps copies, as topst-mini
 *  grid-navigation/ui/build.sh does. */
const LICENSE_COPIES: Record<string, string> = {
  "@astryxdesign/core": "Astryx-LICENSE",
  "@astryxdesign/theme-neutral": "Astryx-LICENSE",
  "@stylexjs/stylex": "StyleX-LICENSE",
};

/** One licence per package the bundle actually holds, read from the build's own input list. A package with
 *  no licence file and no copy in ui/ fails the build, so a new dependency cannot ship without its notice. */
async function notices(uiDir: string, inputs: string[]): Promise<string> {
  const pkgs = new Map<string, string>();
  for (const input of inputs) {
    const m = input.match(/^(.*node_modules\/((?:@[^/]+\/)?[^/]+))\//);
    if (m) pkgs.set(m[2]!, m[1]!);
  }
  const parts: string[] = [];
  for (const [pkg, dir] of [...pkgs].sort(([a], [b]) => a.localeCompare(b))) {
    const names = ["LICENSE", "LICENSE.md"].map((n) => join(dir, n));
    if (LICENSE_COPIES[pkg]) names.push(join(uiDir, LICENSE_COPIES[pkg]));
    const found = await Promise.all(names.map((f) => Bun.file(f).exists()));
    const file = names[found.indexOf(true)];
    if (!file) throw new Error(`bundle: ${pkg} has no licence file; add a copy to ui/ and LICENSE_COPIES`);
    parts.push(`\n${pkg}\n${await Bun.file(file).text()}`);
  }
  return `\n/*! Third-party notices\n${parts.join("").replaceAll("*/", "* /")}\n*/\n`;
}

/** ui/viewer.tsx and everything it imports, as one browser IIFE with no import statements, production React. */
export async function bundleScript(uiDir: string): Promise<string> {
  const out = await Bun.build({
    entrypoints: [join(uiDir, "viewer.tsx")],
    target: "browser",
    format: "iife",
    minify: true,
    metafile: true,
    throw: true,
  });
  const inputs = Object.keys(out.metafile?.inputs ?? {}).map((p) => resolve(p));
  return (await out.outputs[0]!.text()) + (await notices(uiDir, inputs));
}

/** Astryx's reset, components and neutral theme, then ui/style.css, concatenated verbatim so their cascade
 *  layers, @scope and @property rules survive (topst-mini build.sh). */
export async function bundleStyle(uiDir: string): Promise<string> {
  const files = [
    Bun.resolveSync("@astryxdesign/core/reset.css", uiDir),
    Bun.resolveSync("@astryxdesign/core/astryx.css", uiDir),
    Bun.resolveSync("@astryxdesign/theme-neutral/theme.css", uiDir),
    join(uiDir, "style.css"),
  ];
  return (await Promise.all(files.map((f) => Bun.file(f).text()))).join("\n");
}
