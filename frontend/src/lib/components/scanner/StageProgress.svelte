<script lang="ts">
  // How far a running measurement's job is, as a small circle (Skeleton Progress):
  // filled by stage (stageShare). A stage without a place in that order (a scan
  // job's, or none known yet) turns the circle indeterminate.
  import { Progress } from "@skeletonlabs/skeleton-svelte";
  import { stageLabel, stageShare } from "./labels";

  let { stage }: { stage: string } = $props();
</script>

<Progress value={stageShare(stage)} class="w-fit! shrink-0">
  <Progress.Circle class="[--size:--spacing(3)] [--thickness:2px]" aria-label={stageLabel(stage)}>
    <Progress.CircleTrack class="stroke-current! opacity-25" />
    <Progress.CircleRange class="stroke-current!" />
  </Progress.Circle>
</Progress>
