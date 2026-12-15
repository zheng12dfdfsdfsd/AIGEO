#!/usr/bin/env node
/**
 * 门禁：E2E 不允许存在 skipped 用例。
 * 读取 Playwright JUnit 报告，发现 <skipped> 时列出用例并退出 1。
 */
import { readFileSync } from "node:fs";

const file = process.argv[2] || "e2e/report/junit.xml";
const xml = readFileSync(file, "utf-8");

const total = (xml.match(/<testcase\b/g) ?? []).length;
const skipTags = [...xml.matchAll(/<skipped\b[^>]*\/?>/g)];

if (skipTags.length > 0) {
  const names = skipTags.map((match) => {
    const before = xml.slice(0, match.index ?? 0);
    const start = before.lastIndexOf("<testcase");
    const head = xml.slice(start, start + 600);
    const name = head.match(/name="([^"]*)"/)?.[1] ?? "(unknown)";
    const className = head.match(/classname="([^"]*)"/)?.[1] ?? "";
    return `${className} :: ${name}`;
  });
  console.error(`发现 ${names.length} 条 skipped 用例，E2E 门禁失败：`);
  for (const name of names) console.error(`  - ${name}`);
  process.exit(1);
}

console.log(`E2E skip 检查通过：${total} 条用例全部执行，无 skipped。`);
