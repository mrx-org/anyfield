<script lang="ts">
  // A file's name as a button: in a chat it sends `"name": <sha256>` there (so the
  // user and the AI get the hash without a copy button); elsewhere it copies that line.
  // A notice bottom right (Toaster) says it worked, or why not.
  import { m } from "../../../paraglide/messages.js";
  import type { AnyfieldClient } from "../../client/anyfield";
  import { handFile } from "../../files";

  let { client, name, sha256 }: { client: AnyfieldClient; name: string; sha256: string } = $props();

  const chat = $derived(!!client.transport.sendToChat);

  const hand = () => handFile(client, name, sha256);
</script>

<button
  type="button"
  class="btn btn-sm preset-tonal max-w-full justify-start"
  title={chat ? m.files_send_name() : m.files_copy_name()}
  onclick={hand}
>
  <span class="truncate">{name || sha256.slice(0, 12)}</span>
</button>
