import type { Editor } from "@tiptap/react"
import type { Node as PMNode } from "@tiptap/pm/model"

/**
 * Serialize the Tiptap doc to Markdown so the backend receives RICH text
 * (bold, lists/points, etc.) rather than flattened plain text. Mentions render
 * as "@Label". Covers the StarterKit node/mark set.
 */
export function serializeMarkdown(editor: Editor): string {
  const out: string[] = []
  editor.state.doc.forEach((node) => out.push(block(node)))
  return out
    .join("\n\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

function block(node: PMNode, depth = 0): string {
  switch (node.type.name) {
    case "heading":
      return `${"#".repeat(Number(node.attrs.level) || 1)} ${inline(node)}`
    case "codeBlock":
      return "```\n" + node.textContent + "\n```"
    case "blockquote": {
      const parts: string[] = []
      node.forEach((child) => parts.push(block(child, depth)))
      return parts
        .join("\n")
        .split("\n")
        .map((line) => `> ${line}`)
        .join("\n")
    }
    case "bulletList": {
      const items: string[] = []
      node.forEach((li) => items.push(listItem(li, depth, "- ")))
      return items.join("\n")
    }
    case "orderedList": {
      const start = Number(node.attrs.start) || 1
      const items: string[] = []
      node.forEach((li, _offset, index) => items.push(listItem(li, depth, `${start + index}. `)))
      return items.join("\n")
    }
    case "paragraph":
    default:
      return inline(node)
  }
}

function listItem(li: PMNode, depth: number, marker: string): string {
  const indent = "  ".repeat(depth)
  const lines: string[] = []
  li.forEach((child) => {
    if (child.type.name === "bulletList" || child.type.name === "orderedList") {
      lines.push(block(child, depth + 1))
    } else {
      lines.push(`${indent}${marker}${inline(child)}`)
    }
  })
  return lines.join("\n")
}

function inline(node: PMNode): string {
  let out = ""
  node.forEach((child) => {
    if (child.type.name === "mention") {
      out += `@${child.attrs.label ?? child.attrs.id}`
    } else if (child.type.name === "hardBreak") {
      out += "\n"
    } else if (child.isText) {
      out += applyMarks(child.text ?? "", child)
    } else {
      out += inline(child)
    }
  })
  return out
}

function applyMarks(text: string, node: PMNode): string {
  let t = text
  node.marks.forEach((mark) => {
    switch (mark.type.name) {
      case "bold":
        t = `**${t}**`
        break
      case "italic":
        t = `*${t}*`
        break
      case "strike":
        t = `~~${t}~~`
        break
      case "code":
        t = `\`${t}\``
        break
    }
  })
  return t
}
