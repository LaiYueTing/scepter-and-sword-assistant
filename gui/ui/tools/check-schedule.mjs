// 驗任務卡時間欄的文字轉換：顯示與寫回要對得起來。
import assert from 'node:assert/strict'
import { countdownFull, countdownShort, formatWeekly, joinClocks, parseTimes, splitWeekly } from '../src/data/schedule.js'

const chaos = ['週日 10:00', '週日 14:00', '週日 21:30']
assert.deepEqual(splitWeekly(chaos), { day: '週日', text: '10:00, 14:00, 21:30' })
assert.deepEqual(parseTimes(splitWeekly(chaos).text, true, '週日'), chaos)
assert.deepEqual(parseTimes('週一 08:00、09:00', true, '週日'), ['週一 08:00', '週一 09:00'])
assert.deepEqual(splitWeekly(['週一 08:00', '週三 09:00']),
  { day: '', text: '週一 08:00、週三 09:00' })
assert.deepEqual(splitWeekly([]), { day: '', text: '' })

assert.equal(formatWeekly(chaos), '週日 10:00、14:00、21:30')
assert.deepEqual(parseTimes(formatWeekly(chaos), true), chaos)

const mixed = ['週一 08:00', '週一 09:00', '週三 09:00']
assert.equal(formatWeekly(mixed), '週一 08:00、09:00、週三 09:00')
assert.deepEqual(parseTimes(formatWeekly(mixed), true), mixed)

assert.deepEqual(parseTimes('週一 08:05', true), ['週一 08:05'])
assert.deepEqual(parseTimes('週一08:05，週二 09:00', true), ['週一 08:05', '週二 09:00'])
assert.deepEqual(parseTimes('週一', true), ['週一'])
assert.deepEqual(parseTimes('週一 週二 08:00', true), ['週一', '週二 08:00'])
assert.deepEqual(parseTimes('08:00', true), ['08:00'])
assert.deepEqual(parseTimes('', true), [])

assert.deepEqual(parseTimes('12:30、21:00', false), ['12:30', '21:00'])
assert.deepEqual(parseTimes('12:30 21:00', false), ['12:30', '21:00'])

assert.deepEqual(parseTimes(joinClocks(['12:30', '21:00']), false), ['12:30', '21:00'])

assert.equal(countdownShort(12), '12 分後')
assert.equal(countdownShort(5 * 60 + 3), '5 小時後')
assert.equal(countdownShort(93 * 60), '3 天後')
assert.equal(countdownFull(93 * 60 + 5), '3 天 21 小時 5 分後')
assert.equal(countdownFull(65), '1 小時 5 分後')

console.log('check-schedule 通過')
