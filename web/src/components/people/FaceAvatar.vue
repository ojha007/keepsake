<script setup>
// Round face crop drawn from a thumbnail and a face box (fractions of the image).
import { onMounted, ref, watch } from "vue";

const props = defineProps({
  url: { type: String, default: null },
  box: { type: Object, default: null },
  size: { type: Number, default: 160 },
});
const canvas = ref(null);

function draw() {
  if (!props.url || !props.box || !canvas.value) return;
  const img = new Image();
  img.onload = () => {
    const c = canvas.value;
    if (!c) return;
    c.width = c.height = props.size;
    const W = img.naturalWidth, H = img.naturalHeight, b = props.box;
    const cx = (b.left + b.width / 2) * W, cy = (b.top + b.height / 2) * H;
    const side = Math.min(Math.max(b.width * W, b.height * H) * 1.7, W, H);
    const sx = Math.min(Math.max(cx - side / 2, 0), W - side);
    const sy = Math.min(Math.max(cy - side / 2, 0), H - side);
    c.getContext("2d").drawImage(img, sx, sy, side, side, 0, 0, props.size, props.size);
  };
  img.src = props.url;
}
onMounted(draw);
watch(() => [props.url, props.box], draw);
</script>

<template>
  <div class="face"><canvas ref="canvas" aria-hidden="true"></canvas></div>
</template>

<style scoped>
.face { width: 100%; aspect-ratio: 1; border-radius: 50%; overflow: hidden; background: var(--surface-2); }
canvas { width: 100%; height: 100%; display: block; }
</style>
