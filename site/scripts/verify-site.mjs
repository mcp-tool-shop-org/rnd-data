#!/usr/bin/env node
/**
 * Zero-dependency build-time verification script for the static Astro/Starlight site.
 *
 * Checks:
 *  1. site/dist/index.html exists and is non-empty.
 *  2. Internal /rnd-data/... href/src (and same-origin og:image/twitter:image)
 *     links resolve across site/dist/**\/*.html.
 *
 * Usage:
 *   node scripts/verify-site.mjs [--dist <path>]
 *   VERIFY_SITE_DIST=<path> node scripts/verify-site.mjs
 */

import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const SITE_ROOT = path.resolve(SCRIPT_DIR, '..');
const SITE_ORIGIN = 'https://mcp-tool-shop-org.github.io';
const BASE_PATH = '/rnd-data';

function parseArgs(argv) {
  let distDir = process.env.VERIFY_SITE_DIST
    ? path.resolve(process.env.VERIFY_SITE_DIST)
    : path.join(SITE_ROOT, 'dist');

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--dist' && argv[i + 1]) {
      distDir = path.resolve(argv[i + 1]);
      i += 1;
    } else if (arg.startsWith('--dist=')) {
      distDir = path.resolve(arg.slice('--dist='.length));
    } else if (arg === '--help' || arg === '-h') {
      console.log('Usage: node scripts/verify-site.mjs [--dist <distDir>]');
      process.exit(0);
    } else {
      throw new Error(`Unknown CLI argument: ${arg}`);
    }
  }
  return { distDir };
}

function decodeXmlEntities(text) {
  return text.replace(/&(amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);/g, (m, ent) => {
    if (ent === 'amp') return '&';
    if (ent === 'lt') return '<';
    if (ent === 'gt') return '>';
    if (ent === 'quot') return '"';
    if (ent === 'apos') return "'";
    if (ent.startsWith('#x') || ent.startsWith('#X')) {
      return String.fromCodePoint(Number.parseInt(ent.slice(2), 16));
    }
    if (ent.startsWith('#')) {
      return String.fromCodePoint(Number.parseInt(ent.slice(1), 10));
    }
    return m;
  });
}

function collectFiles(dir, predicate, acc = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      collectFiles(full, predicate, acc);
    } else if (entry.isFile() && predicate(full)) {
      acc.push(full);
    }
  }
  return acc;
}

function resolveDistTarget(distDir, rawRef) {
  let target = rawRef.trim();
  if (target.startsWith(`${SITE_ORIGIN}${BASE_PATH}`)) {
    target = target.slice(SITE_ORIGIN.length);
  }
  if (target !== BASE_PATH && !target.startsWith(`${BASE_PATH}/`)) {
    return null;
  }

  // Strip hash and query string
  const hashIdx = target.indexOf('#');
  if (hashIdx !== -1) target = target.slice(0, hashIdx);
  const queryIdx = target.indexOf('?');
  if (queryIdx !== -1) target = target.slice(0, queryIdx);

  let rel = target.slice(BASE_PATH.length);
  try {
    rel = decodeURIComponent(rel);
  } catch {
    return { ok: false, reason: 'invalid URI encoding' };
  }

  if (rel === '' || rel === '/') {
    const idx = path.join(distDir, 'index.html');
    return existsSync(idx) && statSync(idx).isFile()
      ? { ok: true, resolved: idx }
      : { ok: false, reason: 'missing index.html' };
  }

  const trimmed = rel.replace(/^\/+/, '');
  const resolvedRoot = path.resolve(distDir);
  const candidate = path.resolve(resolvedRoot, trimmed);
  if (candidate !== resolvedRoot && !candidate.startsWith(`${resolvedRoot}${path.sep}`)) {
    return { ok: false, reason: 'path traversal outside dist' };
  }

  if (trimmed.endsWith('/')) {
    const idx = path.join(candidate, 'index.html');
    return existsSync(idx) && statSync(idx).isFile()
      ? { ok: true, resolved: idx }
      : { ok: false, reason: `missing ${path.relative(resolvedRoot, idx)}` };
  }

  if (existsSync(candidate) && statSync(candidate).isFile()) {
    return { ok: true, resolved: candidate };
  }
  const asDirIndex = path.join(candidate, 'index.html');
  if (existsSync(asDirIndex) && statSync(asDirIndex).isFile()) {
    return { ok: true, resolved: asDirIndex };
  }
  const asHtml = `${candidate}.html`;
  if (existsSync(asHtml) && statSync(asHtml).isFile()) {
    return { ok: true, resolved: asHtml };
  }

  return { ok: false, reason: `missing ${trimmed}` };
}

/**
 * Linear character scanner extracting HTML opening tags (`{ tagName, attrStr }`)
 * while skipping `<!-- ... -->` comments and `<script>` / `<style>` raw-text bodies
 * (including `</script >` whitespace variants) without regex HTML sanitization.
 */
function isAsciiAlpha(code) {
  return (code >= 65 && code <= 90) || (code >= 97 && code <= 122);
}

function isTagNameChar(code) {
  return (
    isAsciiAlpha(code) ||
    (code >= 48 && code <= 57) ||
    code === 45 || // -
    code === 95 || // _
    code === 58 // :
  );
}

function findRawTextCloseEnd(html, fromIdx, lowerTagName) {
  const len = html.length;
  const tLen = lowerTagName.length;
  let idx = fromIdx;
  while (idx < len) {
    const lt = html.indexOf('</', idx);
    if (lt === -1) return len;
    const nameStart = lt + 2;
    if (
      nameStart + tLen <= len &&
      html.slice(nameStart, nameStart + tLen).toLowerCase() === lowerTagName
    ) {
      let cur = nameStart + tLen;
      while (cur < len && /\s/.test(html[cur])) cur += 1;
      if (cur < len && html[cur] === '>') {
        return cur + 1;
      }
    }
    idx = nameStart;
  }
  return len;
}

function scanHtmlOpeningTags(html) {
  const tags = [];
  const len = html.length;
  let i = 0;

  while (i < len) {
    const lt = html.indexOf('<', i);
    if (lt === -1) break;

    if (html.startsWith('<!--', lt)) {
      const endComment = html.indexOf('-->', lt + 4);
      i = endComment === -1 ? len : endComment + 3;
      continue;
    }

    const firstCode = html.charCodeAt(lt + 1);
    if (!isAsciiAlpha(firstCode)) {
      i = lt + 1;
      continue;
    }

    let nameEnd = lt + 2;
    while (nameEnd < len && isTagNameChar(html.charCodeAt(nameEnd))) {
      nameEnd += 1;
    }
    const tagName = html.slice(lt + 1, nameEnd).toLowerCase();

    let cur = nameEnd;
    let quote = '';
    while (cur < len) {
      const ch = html[cur];
      if (quote) {
        if (ch === quote) quote = '';
      } else if (ch === '"' || ch === "'") {
        quote = ch;
      } else if (ch === '>') {
        break;
      }
      cur += 1;
    }
    if (cur >= len) break;

    const rawAttrs = html.slice(nameEnd, cur);
    const selfClosing = rawAttrs.trimEnd().endsWith('/');
    tags.push({ tagName, attrStr: rawAttrs });
    i = cur + 1;

    if (!selfClosing && (tagName === 'script' || tagName === 'style')) {
      i = findRawTextCloseEnd(html, i, tagName);
    }
  }

  return tags;
}

/**
 * Scan HTML tags (skipping <script>/<style> bodies) for internal /rnd-data/... href, src,
 * and same-origin og:image/twitter:image content URLs.
 */
function extractInternalRefsFromHtml(html) {
  const refs = [];
  const attrRe = /(?:^|\s)(href|src|content|property|name)\s*=\s*(?:"([^"]*)"|'([^']*)')/gi;

  for (const { tagName, attrStr } of scanHtmlOpeningTags(html)) {
    if (!attrStr) continue;

    const attrs = {};
    attrRe.lastIndex = 0;
    let attrMatch;
    while ((attrMatch = attrRe.exec(attrStr)) !== null) {
      const key = attrMatch[1].toLowerCase();
      const val = decodeXmlEntities((attrMatch[2] ?? attrMatch[3] ?? '').trim());
      attrs[key] = val;
    }

    if (attrs.href) refs.push(attrs.href);
    if (attrs.src) refs.push(attrs.src);
    if (
      tagName === 'meta' &&
      attrs.content &&
      (attrs.property === 'og:image' || attrs.name === 'twitter:image')
    ) {
      refs.push(attrs.content);
    }
  }
  return refs;
}

function verifyInternalLinks(distDir, errors) {
  const indexPath = path.join(distDir, 'index.html');
  if (!existsSync(indexPath) || !statSync(indexPath).isFile() || statSync(indexPath).size === 0) {
    errors.push(`Required entry page missing or empty: ${path.relative(distDir, indexPath)}`);
  }

  const htmlFiles = collectFiles(distDir, (f) => f.endsWith('.html'));
  if (htmlFiles.length === 0) {
    errors.push(`No HTML files found under ${distDir}`);
    return { htmlCount: 0, checkedRefs: 0 };
  }

  let checkedRefs = 0;
  const broken = new Set();

  for (const htmlFile of htmlFiles) {
    const relHtml = path.relative(distDir, htmlFile).replace(/\\/g, '/');
    const html = readFileSync(htmlFile, 'utf8');
    const refs = extractInternalRefsFromHtml(html);

    for (const ref of refs) {
      const isInternal =
        ref === BASE_PATH ||
        ref.startsWith(`${BASE_PATH}/`) ||
        ref.startsWith(`${SITE_ORIGIN}${BASE_PATH}/`) ||
        ref === `${SITE_ORIGIN}${BASE_PATH}`;
      if (!isInternal) continue;

      checkedRefs += 1;
      const res = resolveDistTarget(distDir, ref);
      if (!res || !res.ok) {
        const key = `${relHtml} -> ${ref}`;
        if (!broken.has(key)) {
          broken.add(key);
          errors.push(`Broken internal ref in ${relHtml}: "${ref}" (${res?.reason ?? 'unresolved'})`);
        }
      }
    }
  }

  return { htmlCount: htmlFiles.length, checkedRefs };
}

function main() {
  const { distDir } = parseArgs(process.argv.slice(2));
  const errors = [];

  if (!existsSync(distDir) || !statSync(distDir).isDirectory()) {
    console.error(`verify-site: dist directory not found: ${distDir}`);
    process.exit(1);
  }

  const linkStats = verifyInternalLinks(distDir, errors);

  if (errors.length > 0) {
    console.error(`verify-site: FAILED with ${errors.length} error(s):`);
    for (const err of errors) {
      console.error(`  - ${err}`);
    }
    process.exit(1);
  }

  console.log(
    `verify-site: OK — HTML (${linkStats.htmlCount} pages, ${linkStats.checkedRefs} internal ${BASE_PATH} refs verified).`,
  );
}

main();
