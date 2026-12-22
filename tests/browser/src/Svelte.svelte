<script>
  let shows = $state([]), open = $state(null);
  $effect(() => { fetch("/api/tour?delay=200").then(r => r.json()).then(d => (shows = d)); });
</script>
<section>
  <h2>Fechas</h2>
  {#each shows as s (s.id)}
    <div class="row"><div class="head" onclick={() => (open = open === s.id ? null : s.id)}>{s.city}</div>
      {#if open === s.id}<div class="body">{s.date} · {s.venue}<span onclick={() => (window.__did = s.id)}>Reservar</span></div>{/if}
    </div>
  {/each}
</section>
