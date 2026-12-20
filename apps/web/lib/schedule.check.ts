/**
 * Round-trips every cron shape the template catalogue actually uses, and
 * proves no description leaks the expression.
 *
 *   npx tsc lib/schedule.ts lib/schedule.check.ts --outDir /tmp/sched \
 *     --module commonjs --target es2020 && node /tmp/sched/schedule.check.js
 */
import { describeSchedule, parseCron, toCron } from "./schedule"

const CATALOGUE = [
  "0 8 * * *", "0 10 * * 1", "0 9 * * *", "0 10 * * *", "0 9 * * 1",
  "0 10 * * 1-5", "0 7 * * *", "0 10 1 * *", "0 9 1 * *", "0 18 * * *",
  "0 */4 * * *", "0 * * * *", "0 10 8 * *", "0 11 * * 1", "0 10 3 * *",
  "0 4 1 * *", "0 4 * * 1", "0 9,15 * * *", "0 11 * * 4", "0 */2 * * *",
  "0 */6 * * *", "0 3 * * *", "*/30 * * * *", "0 11 1 * *", "0 16 * * *",
  "0 8,13 * * *", "0 21 * * *", "0 10 * * 4", "0 11 * * 2", "0 5 * * 1",
  "0 8,12,16,20 * * *", "0 8 * * 1", "0 19 * * *", "0 10 5 * *", "0 17 * * *",
  "0 2 * * *", "0 10,15 * * *", "0 10,16 * * *", "30 19 * * *", "0 10 10 * *",
  "0 11 * * *", "0 10 12 * *", "0 11 * * 3", "0 10 * * 2", "0 10 16 * *",
  "30 7 * * *", "*/15 * * * *", "0 23 * * *", "0 22 * * 0", "0 10 20 * *",
]

let failed = 0
const fail = (message: string) => {
  console.error(`FAIL ${message}`)
  failed += 1
}

for (const cron of CATALOGUE) {
  const parsed = parseCron(cron)
  if (!parsed) {
    fail(`${cron} did not parse`)
    continue
  }
  if (toCron(parsed) !== cron) fail(`${cron} round-tripped to ${toCron(parsed)}`)
  const words = describeSchedule(cron, "Asia/Kolkata")
  if (!words || /[*/]/.test(words)) fail(`${cron} described as "${words}"`)
  if (words === "On a custom schedule") fail(`${cron} fell back to custom`)
  console.log(`${cron.padEnd(20)} ${words}`)
}

// Sunday is written 0 or 7; both mean Sunday, and 7 normalises to 0.
if (describeSchedule("0 22 * * 7") !== describeSchedule("0 22 * * 0")) fail("weekday 7 != 0")
// Outside the vocabulary: words, never the expression.
if (describeSchedule("0 9 1 1 *") !== "On a custom schedule") fail("no fallback for a yearly cron")
if (describeSchedule(null) !== null) fail("null should stay null")

console.log(failed ? `\n${failed} failed` : "\nall schedules round-trip")
process.exit(failed ? 1 : 0)
