import { api } from "@openrag/frontend/src/api/client";
import { useAction } from "@openrag/frontend/src/api/queries";
import { errorText } from "@openrag/frontend/src/lib";
import { Button, TextField, useToast } from "@openrag/frontend/src/ui";
import { GUARDRAILS } from "@openrag/frontend/src/ui/guardrails";
import { Loaded } from "./Loaded";
import { useCompanySettings } from "./queries";
import type { CompanySettings } from "./types";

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
        <fieldset className="choices"><legend>Guardrails for everyone</legend>
          <p className="muted">They apply to chats and to all agents. The owner of an agent can add more, not switch these off. What they stop is listed under Guardrails.</p>
          {GUARDRAILS.map(([key, title, text]) => (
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
