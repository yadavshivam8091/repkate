import { redirect } from "next/navigation"

/** Workflows is the shelf with things on it, so it is what "Library" means. */
export default function LibraryIndex() {
  redirect("/library/workflows")
}
