/**
 * Composer feature flags. Tools that aren't ready (video upload, screen share,
 * audio talk) are OFF by default and only render when enabled — flip via env
 * (NEXT_PUBLIC_COMPOSER_*) per environment. "Enable only then enable."
 */
function flag(value: string | undefined, fallback: boolean): boolean {
  if (value === undefined || value === "") return fallback
  return value === "true" || value === "1"
}

export const composerConfig = {
  /** Template shortcut → /templates. */
  templates: flag(process.env.NEXT_PUBLIC_COMPOSER_TEMPLATES, true),
  /** "+" upload-a-video reference. */
  videoUpload: flag(process.env.NEXT_PUBLIC_COMPOSER_VIDEO, false),
  /** Share-screen for context. */
  shareScreen: flag(process.env.NEXT_PUBLIC_COMPOSER_SHARE_SCREEN, false),
  /** Round, Gemini-style live audio "talk" button. */
  audioTalk: flag(process.env.NEXT_PUBLIC_COMPOSER_AUDIO_TALK, false),
  /** Rendered rich-text preview toggle. */
  preview: flag(process.env.NEXT_PUBLIC_COMPOSER_PREVIEW, true),
  /** Mic → speech-to-text dictation. */
  speechToText: flag(process.env.NEXT_PUBLIC_COMPOSER_STT, true),
} as const
