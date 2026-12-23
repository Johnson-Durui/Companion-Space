import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { api, bodyOf, voiceSettingsKey } from "../../app/api";
import { Problem } from "../../app/ui";
import { Button, Volume2 } from "../../ui";
import t from "../../locales/zh-CN.json";
import { silenceReason, useTutorSpeech } from "./use-tutor-speech";

export type VoiceChoiceValue = "online" | "this_pc" | "captions";

export const voiceChoiceKey = ["voice-choice"] as const;

/** Where the tutor's words go. `ask` is set until the learner has chosen, unless the model runs on this PC. */
export function useVoiceChoice(characterId?: string, enabled = true) {
  return useQuery({
    queryKey: [...voiceChoiceKey, characterId ?? null],
    queryFn: async () =>
      bodyOf(await api.GET("/api/v2/voice/choice", { params: { query: { character_id: characterId ?? null } } })),
    enabled,
  });
}

const OPTIONS = [
  { value: "online", engine: "edge" },
  { value: "this_pc", engine: "this_pc" },
  { value: "captions", engine: undefined },
] as const;

/** The question "Where should the tutor's voice come from?" for the settings and before the first class. */
export function VoiceChoice({ characterId, onChosen }: {
  characterId?: string;
  onChosen?: (choice: VoiceChoiceValue) => void;
}) {
  const copy = t.voiceChoice;
  const queries = useQueryClient();
  const state = useVoiceChoice(characterId);
  const speech = useTutorSpeech();
  const save = useMutation({
    mutationFn: async (choice: VoiceChoiceValue) => bodyOf(await api.PUT("/api/v2/voice/choice", { body: { choice } })),
    onSuccess: async (_, choice) => {
      await Promise.all([
        queries.invalidateQueries({ queryKey: voiceChoiceKey }),
        queries.invalidateQueries({ queryKey: voiceSettingsKey }),
        queries.invalidateQueries({ queryKey: ["voice-engines"] }),
        queries.invalidateQueries({ queryKey: ["runtime-status"] }),
      ]);
      onChosen?.(choice);
    },
  });
  const chosen = save.isPending ? save.variables : state.data?.choice;

  return (
    <fieldset className="grid gap-3" data-testid="voice-choice">
      <legend className="text-body font-semibold text-fg-primary">{copy.question}</legend>
      <p className="text-ui text-fg-secondary">{copy.lead}</p>
      <div className="grid gap-2.5 lg:grid-cols-3">
        {OPTIONS.map(({ value, engine }) => (
          <div
            key={value}
            className={clsx(
              "grid content-between gap-3 rounded-lg border p-3.5",
              chosen === value ? "border-accent bg-accent-soft/35" : "border-line-subtle bg-surface-page",
            )}
          >
            <label className="grid cursor-pointer gap-1.5">
              <span className="flex min-h-6 items-center gap-2 text-ui font-medium text-fg-primary">
                <input
                  type="radio"
                  name="voice-choice"
                  className="size-4 accent-accent"
                  checked={chosen === value}
                  disabled={save.isPending}
                  onChange={() => save.mutate(value)}
                />
                {copy.options[value].title}
              </span>
              <span className="text-caption text-fg-secondary">{copy.options[value].hint}</span>
            </label>
            {engine ? (
              <div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  pending={speech.loading}
                  leftIcon={<Volume2 size={14} aria-hidden="true" />}
                  onClick={() => void speech.speak({ characterId, engine })}
                >
                  {copy.listen}
                </Button>
              </div>
            ) : null}
          </div>
        ))}
      </div>
      {state.data?.service ? (
        <p className="text-caption text-fg-secondary" role="status">
          {copy.goesTo.replace("{service}", state.data.service)}
        </p>
      ) : null}
      {speech.unavailable ? (
        <p className="text-caption text-warn-text" role="status">{silenceReason(speech.degradedReason)}</p>
      ) : null}
      {save.isError ? <Problem error={save.error} /> : null}
    </fieldset>
  );
}
