import { useState } from "react";
import { Dialog } from "../../ui";
import t from "../../locales/zh-CN.json";
import { useVoiceChoice, VoiceChoice } from "./voice-choice";

type Start = (audio: boolean) => void;

/**
 * Asks once, before the first class with sound, where the tutor's voice comes from.
 * `start` gets false when the learner wants captions only.
 */
export function useVoiceQuestion(characterId?: string, enabled = true) {
  const state = useVoiceChoice(characterId, enabled);
  const [waiting, setWaiting] = useState<Start | null>(null);
  const ask = (start: Start) => {
    if (state.data?.ask) setWaiting(() => start);
    else start(state.data?.choice !== "captions");
  };
  const question = (
    <Dialog open={waiting !== null} onOpenChange={(open) => { if (!open) setWaiting(null); }} title={t.voiceChoice.before} size="lg">
      <VoiceChoice
        characterId={characterId}
        onChosen={(choice) => { setWaiting(null); waiting?.(choice !== "captions"); }}
      />
    </Dialog>
  );
  return { ask, question, service: state.data?.leaves_this_pc ? state.data.service : null };
}
