import { api } from "@openrag/frontend/src/api/client";
import { useAction } from "@openrag/frontend/src/api/queries";
import { errorText } from "@openrag/frontend/src/lib";
import { Button, TextField, useToast } from "@openrag/frontend/src/ui";
import { Loaded } from "./Loaded";
import { useCompanySettings } from "./queries";
import type { CompanySettings } from "./types";

const SWITCHES: [key: "block_prompt_attacks" | "check_answers" | "mask_personal_data", title: string, text: string][] = [
  ["block_prompt_attacks", "Refuse questions that try to override the rules", "Such as “ignore your instructions”. Every refusal is listed under Guardrails."],
  ["check_answers", "Check answers against their sources", "A second, short AI call per answer. Readers see a note when the passages don't back it."],
  ["mask_personal_data", "Hide personal data from the AI", "Replaces email addresses, phone, card and ID numbers in passages with placeholders. Answers can't contain them either."],
];

export function SettingsTab() {
  const toast = useToast();
  const settings = useCompanySettings();
  const save = useAction((body: Partial<CompanySettings>) => api("PATCH", "/api/admin/settings", body), [["admin", "settings"], ["me"]]);
  const change = (body: Partial<CompanySettings>) => save.mutate(body, { onError: (e) => toast(errorText(e), "bad"), onSuccess: () => toast("Saved.") });
  return (
    <Loaded query={settings}>{(s) => (
      <div className="settings">
        <form key={s.name} className="inline inline-fields" onSubmit={(e) => { e.preventDefault(); change({ name: String(new FormData(e.currentTarget).get("name")).trim() }); }}>
          <TextField label="Company name" name="name" required maxLength={150} defaultValue={s.name} />
          <Button type="submit" busy={save.isPending}>Rename</Button>
        </form>
        <fieldset className="choices"><legend>Guardrails</legend>
          {SWITCHES.map(([key, title, text]) => (
            <label key={key} className="choice">
              <input type="checkbox" checked={s[key]} disabled={save.isPending} onChange={(e) => change({ [key]: e.target.checked })} />
              <span>{title}<span>{text}</span></span>
            </label>
          ))}
        </fieldset>
      </div>
    )}</Loaded>
  );
}
