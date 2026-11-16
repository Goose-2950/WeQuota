import { computed } from 'vue'

/** ECharts 不能直接读 CSS 变量，这里提供一套与深空主题一致的图表色。 */
export const chartColors = computed(() => ({
  text: '#f5f8f6',
  muted: '#9aa9a0',
  axis: 'rgba(255, 255, 255, 0.14)',
  grid: 'rgba(255, 255, 255, 0.065)',
  surface: 'rgba(9, 16, 11, 0.9)',
  surface2: 'rgba(255, 255, 255, 0.035)',
  tooltip: 'rgba(4, 9, 6, 0.96)',
  border: 'rgba(40, 232, 125, 0.26)',
  accent: '#28e87d',
  accent2: '#07c160',
  accentSoft: 'rgba(40, 232, 125, 0.3)',
  ok: '#28e87d',
  warn: '#f5b94c',
  danger: '#ff5a4f',
  purple: '#7dd3fc',
  pie: ['#28e87d', '#07c160', '#78f2ad', '#f5b94c', '#ff5a4f', '#7dd3fc', '#c084fc', '#93a89c']
}))
