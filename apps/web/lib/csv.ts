/**
 * Downloading a table as CSV, correctly, in one place.
 *
 * Every detail here is a bug that was hit rather than a precaution:
 *
 *  · a cell starting with `= + - @` is executed as a FORMULA by Excel and
 *    Sheets, and every name in this product is user-controlled, so cells are
 *    prefix-guarded before quoting
 *  · Excel assumes the platform codepage without a UTF-8 BOM, so a name with ₹
 *    or Devanagari opens as mojibake
 *  · CRLF, per RFC 4180
 *  · the anchor must be IN the document before clicking (Firefox ignores a
 *    detached one) and the object URL must outlive the click — revoking it
 *    synchronously aborts the download in Firefox and Safari
 *
 * It lived inside the workflows table until the apps table needed the same
 * thing; a second copy would have been a second place for those four to rot.
 */
export function downloadCsv({
  filename,
  header,
  rows,
}: {
  filename: string
  header: string[]
  /** Already stringified — the caller knows what its own columns mean. */
  rows: string[][]
}): void {
  const escape = (value: string) => {
    const guarded = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value
    return `"${guarded.replace(/"/g, '""')}"`
  }

  const csv = [header, ...rows].map((row) => row.map(escape).join(",")).join("\r\n")
  const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const link = document.createElement("a")
  link.href = url
  link.download = filename
  link.style.display = "none"
  document.body.appendChild(link)
  link.click()
  window.setTimeout(() => {
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }, 0)
}
