/** 时间显示工具：后端存的是 UTC naive datetime（"2026-12-21T06:34:12"），
 *  浏览器直接 new Date 会当本地时间解析，差 8 小时；这里统一补 Z 再格式化。 */

function toDate(s: string | null | undefined): Date | null {
  if (!s) return null
  const iso = /[zZ]$|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? null : d
}

const pad = (n: number) => String(n).padStart(2, '0')

export function fmtDateTime(s: string | null | undefined): string {
  const d = toDate(s)
  if (!d) return '—'
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function fmtDate(s: string | null | undefined): string {
  const d = toDate(s)
  if (!d) return ''
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function timeAgo(s: string | null | undefined): string {
  const d = toDate(s)
  if (!d) return ''
  const diff = Math.max(0, Date.now() - d.getTime())
  const min = Math.floor(diff / 60000)
  if (min < 1) return '刚刚'
  if (min < 60) return `${min} 分钟前`
  const h = Math.floor(min / 60)
  if (h < 24) return `${h} 小时前`
  return fmtDate(s)
}