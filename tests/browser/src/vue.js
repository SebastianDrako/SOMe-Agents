import { createApp, ref, onMounted, computed } from "vue/dist/vue.esm-bundler.js";
createApp({
  setup() {
    const shows = ref([]), q = ref(""), picked = ref("");
    onMounted(async () => { shows.value = await (await fetch("/api/tour?delay=300")).json(); });
    const list = computed(() => shows.value.filter(s => s.city.toLowerCase().includes(q.value.toLowerCase())));
    return { q, list, picked, buy(s) { window.__did = s.id; picked.value = s.city; } };
  },
  template: `<main><input v-model="q" placeholder="Filtrar ciudad">
    <TransitionGroup tag="ul" name="f"><li v-for="s in list" :key="s.id"><b>{{ s.city }}</b> — {{ s.date }}
      <button @click="buy(s)">Comprar</button></li></TransitionGroup>
    <p v-if="!list.length">Sin resultados</p><p v-if="picked">Elegiste {{ picked }}</p></main>`,
}).mount("#root");
