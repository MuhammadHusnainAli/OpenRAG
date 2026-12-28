import { useState } from "react";
import { api } from "@openrag/frontend/src/api/client";
import { useAction, useMe } from "@openrag/frontend/src/api/queries";
import type { Role } from "@openrag/frontend/src/api/types";
import { errorText, formatDate } from "@openrag/frontend/src/lib";
import { Badge, Button, Confirm, CopyButton, Notice, Select, TextField, useToast } from "@openrag/frontend/src/ui";
import { Loaded } from "./Loaded";
import { useInvites, useMembers } from "./queries";
import type { Invite, Member } from "./types";

const ROLES: Record<Role, string> = { member: "Member", admin: "Admin" };
const roleOptions = Object.entries(ROLES).map(([key, label]) => <option key={key} value={key}>{label}</option>);

export function PeopleTab() {
  const toast = useToast();
  const members = useMembers();
  const invites = useInvites();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const invite = useAction(() => api<Invite & { link: string }>("POST", "/api/admin/invites", { email: email.trim(), role }), [["admin", "invites"]]);
  const revoke = useAction((id: string) => api("DELETE", `/api/admin/invites/${id}`), [["admin", "invites"]]);
  return (
    <>
      <section className="block"><h2>Invite someone</h2>
        <form className="inline inline-fields" onSubmit={(e) => { e.preventDefault(); invite.mutate(undefined, { onSuccess: () => setEmail("") }); }}>
          <TextField label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Select label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>{roleOptions}</Select>
          <Button type="submit" variant="primary" busy={invite.isPending}>Create invitation</Button>
        </form>
        {invite.error && <Notice>{errorText(invite.error)}</Notice>}
        {invite.data && (
          <Notice tone="good" action={<CopyButton text={invite.data.link} label="Copy link" />}>
            Only {invite.data.email} can use this link, once. It won't be shown again.<code className="secret">{invite.data.link}</code>
          </Notice>
        )}
        {!!invites.data?.length && (
          <ul className="rows">{invites.data.map((i) => (
            <li key={i.id}>
              <span>{i.email}</span><span className="muted">{ROLES[i.role]}, expires {formatDate(i.expires_at)}</span>
              <Button size="sm" onClick={() => revoke.mutate(i.id, { onError: (e) => toast(errorText(e), "bad") })}>Withdraw</Button>
            </li>
          ))}</ul>
        )}
      </section>
      <section className="block"><h2>People</h2>
        <Loaded query={members}>{(list) => (
          <div className="table-scroll"><table className="table">
            <caption className="sr">People in this company</caption>
            <thead><tr>
              <th scope="col">Name</th><th scope="col" className="wide-only cell-num">Last signed in</th>
              <th scope="col">Role</th><th scope="col"><span className="sr">Actions</span></th>
            </tr></thead>
            <tbody>{list.map((m) => <MemberRow key={m.id} member={m} />)}</tbody>
          </table></div>
        )}</Loaded>
      </section>
    </>
  );
}

function MemberRow({ member }: { member: Member }) {
  const me = useMe().data;
  const toast = useToast();
  const update = useAction((body: Partial<Member>) => api("PATCH", `/api/admin/members/${member.id}`, body), [["admin", "members"], ["me"]]);
  const change = (body: Partial<Member>) => update.mutate(body, { onError: (e) => toast(errorText(e), "bad") });
  const name = member.display_name || member.email;
  return (
    <tr>
      <td className="cell-main">
        <strong>{name}</strong>{!member.is_active && <> <Badge>Blocked</Badge></>}
        {member.display_name && <span>{member.email}</span>}
        <span className="narrow-only">{member.last_login_at ? `Last signed in ${formatDate(member.last_login_at)}` : "Never signed in"}</span>
      </td>
      <td className="wide-only cell-num muted">{member.last_login_at ? formatDate(member.last_login_at) : "Never"}</td>
      <td><select className="input input-sm" aria-label={`Role of ${name}`} value={member.role} disabled={update.isPending} onChange={(e) => change({ role: e.target.value as Role })}>{roleOptions}</select></td>
      <td className="cell-end">{member.id !== me?.id && (member.is_active ? (
        <Confirm trigger={<Button size="sm">Block</Button>} title={`Block ${name}?`} action="Block"
          body="They are signed out and their API keys stop working. Their documents stay." onConfirm={() => change({ is_active: false })} />
      ) : <Button size="sm" onClick={() => change({ is_active: true })}>Unblock</Button>)}</td>
    </tr>
  );
}
