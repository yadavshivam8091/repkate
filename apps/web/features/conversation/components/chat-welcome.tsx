"use client";

/**
 * The empty session's two opening moves, split across the two panes:
 *
 *  · ChatWelcome    — in the CHAT thread: heading + starter prompts, one click
 *                     sends the message. Gone once the thread has a message.
 *  · TemplatePanel  — REMOVED. It put a searchable template gallery in the build
 *                     pane, which is a second shop now that the Library exists;
 *                     the create dialog and the new-workflow screen both point
 *                     there instead.
 */



const STARTER_PROMPTS = [
  "When a client emails me, post the subject to our Slack",
  "Every Monday 9am, send me a summary of last week's orders",
  "When a form is submitted, add a row to my Google Sheet",
  "Daily GST invoice collection into one folder",
];

export function ChatWelcome({
  onPrompt,
  // Defaults are the workflow door's words; the app door passes its own.
  heading = "What would you like to automate?",
  sub = "Describe it in your own words, or tap a starter.",
  prompts = STARTER_PROMPTS,
}: {
  onPrompt: (text: string) => void;
  heading?: string;
  sub?: string;
  prompts?: readonly string[];
}) {
  return (
    <div className="mx-auto flex w-full max-w-xl flex-col gap-4 py-4">
      <div>
        <div className="text-[15px] font-semibold text-on-surface">
          {heading}
        </div>
        <div className="mt-0.5 text-[12.5px] text-on-surface-variant">
          {sub}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {prompts.map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => onPrompt(prompt)}
            className="rounded-full border border-outline-variant bg-card px-3.5 py-1.5 text-left text-xs text-on-surface-variant transition-colors hover:border-primary hover:text-primary"
          >
            {prompt}
          </button>
        ))}
      </div>
    </div>
  );
}
