<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from "vue";
import { init, use } from "echarts/core";
import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
use([LineChart, GridComponent, TooltipComponent, CanvasRenderer]);
const props = defineProps<{ points: { time: string; count: number }[] }>();
const node = ref<HTMLDivElement>();
let chart: ReturnType<typeof init>;
function paint() {
  chart?.setOption({
    grid: { left: 44, right: 36, top: 22, bottom: 32 },
    tooltip: { trigger: "axis", renderMode: "richText" },
    xAxis: {
      type: "category",
      data: props.points.map((p) => p.time),
      boundaryGap: false,
    },
    yAxis: { type: "value", minInterval: 1 },
    series: [
      {
        type: "line",
        name: "连接数",
        data: props.points.map((p) => p.count),
        color: "#08796b",
        areaStyle: { opacity: 0.08 },
      },
    ],
  });
}
const resize = () => chart?.resize();
onMounted(() => {
  chart = init(node.value!);
  paint();
  window.addEventListener("resize", resize);
});
watch(() => props.points, paint, { deep: true });
onBeforeUnmount(() => {
  window.removeEventListener("resize", resize);
  chart?.dispose();
});
</script>
<template>
  <div class="card">
    <div style="padding: 16px 20px 0">连接数趋势 · 当前会话</div>
    <div ref="node" style="height: 180px"></div>
  </div>
</template>
