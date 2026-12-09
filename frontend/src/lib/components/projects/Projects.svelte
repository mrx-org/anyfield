<script lang="ts">
  // The logged-in user's projects (list_projects): each with its sessions, newest
  // first. A session opens through the shell (`navigate` on the website, the host's
  // link in an MCP App). Logout is the website's: only passed in there.
  import { askConfirm, askText } from "../../dialog.svelte";
  import { formatDateTime } from "../../i18n.svelte";
  import type { Selection } from "../../state/selection";
  import type { ProjectSummary } from "../../types";
  import { m } from "../../../paraglide/messages.js";
  import RefreshButton from "../RefreshButton.svelte";

  let { sel, onlogout }: { sel: Selection; onlogout?: () => void } = $props();

  const projectsRes = $derived(sel.client.projects());
  const projects = $derived(projectsRes.data ?? null);
  const projectsError = $derived(projects === null ? projectsRes.error : null);
  let error = $state<string | null>(null);

  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    error = null;
    try {
      return await fn();
    } catch (e) {
      // The website's transport throws this while the browser leaves for the login
      if (!(e instanceof Error && e.name === "LoginRedirect")) error = e instanceof Error ? e.message : String(e);
    }
  }

  function openSession(event: MouseEvent, key: string, url: string) {
    if (sel.navigate) {
      event.preventDefault();
      sel.navigate(key);
      return;
    }
    const open = sel.client.openLink;
    if (open) {
      event.preventDefault();
      void open(url).catch((e) => {
        error = e instanceof Error ? e.message : String(e);
      });
    }
  }

  async function create() {
    const session = await run(() => sel.client.createProject(`${m.app_new_project()} ${formatDateTime(new Date())}`));
    if (!session) return;
    if (sel.navigate) sel.navigate(session.key);
    else if (sel.client.openLink) await sel.client.openLink(session.web_url);
    else location.assign(session.web_url);
  }

  async function rename(project: ProjectSummary) {
    const name = await askText({ title: m.app_rename_project(), input: project.name, placeholder: m.app_new_name(), confirm: m.app_rename() });
    if (name) await run(() => sel.client.renameProject(project.id, name).then(() => projectsRes.refresh(true)));
  }

  async function remove(project: ProjectSummary) {
    const ok = await askConfirm({
      title: m.app_delete_project(),
      message: m.app_confirm_delete_project({ name: project.name }),
      confirm: m.app_delete(),
      danger: true,
    });
    if (ok) await run(() => sel.client.deleteProject(project.id).then(() => projectsRes.refresh(true)));
  }
</script>

<section class="flex flex-col gap-2">
  <div class="flex items-center">
    <h2 class="text-sm font-semibold uppercase tracking-wide text-muted">{m.app_my_projects()}</h2>
    <span class="ml-auto"></span>
    <RefreshButton resources={[projectsRes]} />
    {#if onlogout}
      <button class="btn btn-sm hover:preset-tonal text-xs" onclick={onlogout}>{m.app_logout()}</button>
    {/if}
  </div>
  {#if projects === null}
    {#if projectsError}
      <p class="text-xs text-error-500">{projectsError}</p>
    {:else}
      <p class="text-xs text-muted">{m.app_loading_projects()}</p>
    {/if}
  {:else}
    <ul class="flex flex-col gap-2">
      {#each projects as project (project.id)}
        <li class="card flex flex-col gap-1 border border-border p-2">
          <div class="flex items-center gap-2">
            <span class="min-w-0 flex-1 truncate font-medium">{project.name}</span>
            <span class="text-xs text-muted">{formatDateTime(new Date(project.updated_at * 1000))}</span>
            <button class="btn btn-sm hover:preset-tonal text-xs" onclick={() => rename(project)}>{m.app_rename()}</button>
            <button class="btn btn-sm hover:preset-tonal-error text-xs" onclick={() => remove(project)}>{m.app_delete()}</button>
          </div>
          <ul class="flex flex-col">
            {#each project.sessions as session (session.key)}
              <li>
                <a
                  class="flex items-center gap-2 rounded px-2 py-1 text-sm hover:preset-tonal"
                  href={sel.navigate ? `/s/${session.key}` : session.web_url}
                  onclick={(e) => openSession(e, session.key, session.web_url)}
                >
                  <span class="size-2.5 shrink-0 rounded-full" style="background: {session.color}" aria-hidden="true"></span>
                  <span class="min-w-0 flex-1 truncate">{session.name}</span>
                  <span class="text-xs text-muted">{formatDateTime(new Date(session.updated_at * 1000))}</span>
                </a>
              </li>
            {/each}
          </ul>
        </li>
      {:else}
        <li class="text-muted">{m.app_no_projects()}</li>
      {/each}
    </ul>
    <button class="btn preset-filled-primary-500 self-start" onclick={create}>{m.app_new_project()}</button>
  {/if}
  {#if error}<p class="text-sm text-red-400">{error}</p>{/if}
</section>
