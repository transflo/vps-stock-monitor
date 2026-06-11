<template>
  <div>
    <!-- 统计卡片 -->
    <el-row :gutter="16" class="stat-row">
      <el-col :xs="12" :sm="6">
        <div class="stat-card stat-blue">
          <div class="stat-value">{{ store.stocks.length }}</div>
          <div class="stat-label">库存监控项</div>
          <div class="stat-icon"><el-icon><Monitor /></el-icon></div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="stat-card stat-green">
          <div class="stat-value">{{ inStock }}</div>
          <div class="stat-label">当前有货</div>
          <div class="stat-icon"><el-icon><CircleCheck /></el-icon></div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="stat-card stat-purple">
          <div class="stat-value">{{ store.watchItems.length }}</div>
          <div class="stat-label">新品监控</div>
          <div class="stat-icon"><el-icon><Bell /></el-icon></div>
        </div>
      </el-col>
      <el-col :xs="12" :sm="6">
        <div class="stat-card stat-orange">
          <div class="stat-value">{{ totalProducts }}</div>
          <div class="stat-label">已知商品</div>
          <div class="stat-icon"><el-icon><Goods /></el-icon></div>
        </div>
      </el-col>
    </el-row>

    <!-- 图表区域 -->
    <el-row :gutter="16">
      <el-col :xs="24" :sm="12">
        <div class="page-card">
          <div class="page-title">库存状态分布</div>
          <v-chart class="chart" :option="pieOption" autoresize />
        </div>
      </el-col>
      <el-col :xs="24" :sm="12">
        <div class="page-card">
          <div class="page-title">监控概览</div>
          <v-chart class="chart" :option="barOption" autoresize />
        </div>
      </el-col>
    </el-row>

    <!-- 最近日志 -->
    <div class="page-card">
      <div class="page-title">📝 最近日志</div>
      <div class="recent-logs">
        <div v-if="recentLogs.length === 0" class="no-logs">暂无日志</div>
        <div v-for="entry in recentLogs" :key="entry.id" class="recent-log-line">
          <span class="log-ts">{{ entry.time }}</span>
          <span>{{ entry.message }}</span>
        </div>
      </div>
      <el-button text type="primary" @click="$router.push('/logs')" style="margin-top: 8px;">
        查看全部日志 →
      </el-button>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useMonitorStore } from '@/stores/monitor'

// ECharts
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { PieChart, BarChart } from 'echarts/charts'
import { TitleComponent, TooltipComponent, LegendComponent, GridComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([PieChart, BarChart, TitleComponent, TooltipComponent, LegendComponent, GridComponent, CanvasRenderer])

const store = useMonitorStore()

onMounted(async () => {
  await Promise.all([store.fetchStocks(), store.fetchWatch(), store.fetchLogs()])
})

const inStock = computed(() => store.getInStockCount())
const outStock = computed(() => store.getOutOfStockCount())
const totalProducts = computed(() => store.watchItems.reduce((s, w) => s + (w.product_count || 0), 0))

const recentLogs = computed(() => store.logs.slice(-10).reverse())

// 饼图
const pieOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
  legend: { bottom: 0 },
  color: ['#67c23a', '#f56c6c', '#909399'],
  series: [{
    type: 'pie',
    radius: ['40%', '70%'],
    avoidLabelOverlap: false,
    itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
    label: { show: true, formatter: '{b}\n{c}' },
    data: [
      { value: inStock.value, name: '有货' },
      { value: outStock.value, name: '缺货' },
      { value: store.stocks.length - inStock.value - outStock.value, name: '未知' }
    ].filter(d => d.value > 0)
  }]
}))

// 柱状图
const barOption = computed(() => {
  return {
    tooltip: { trigger: 'axis' },
    color: ['#409EFF'],
    grid: { left: 40, right: 20, top: 20, bottom: 30 },
    xAxis: {
      type: 'category',
      data: ['库存监控', '有货', '缺货', '新品监控', '已知商品'],
      axisLabel: { fontSize: 11 }
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [{
      type: 'bar',
      data: [
        store.stocks.length,
        inStock.value,
        outStock.value,
        store.watchItems.length,
        totalProducts.value
      ],
      barWidth: '40%',
      itemStyle: {
        borderRadius: [4, 4, 0, 0],
        color: (params) => {
          const colors = ['#409EFF', '#67c23a', '#f56c6c', '#7367f0', '#e6a23c']
          return colors[params.dataIndex] || '#409EFF'
        }
      }
    }]
  }
})
</script>

<style lang="scss" scoped>
.stat-row {
  margin-bottom: 16px;
}

.chart {
  height: 280px;
  width: 100%;
}

.recent-logs {
  max-height: 260px;
  overflow-y: auto;
  font-size: 13px;
  font-family: 'Consolas', monospace;
  background: #fafafa;
  border-radius: 6px;
  padding: 10px 12px;
}

.recent-log-line {
  padding: 2px 0;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}

.log-ts {
  color: #909399;
  margin-right: 8px;
}

.no-logs {
  color: #c0c4cc;
  text-align: center;
  padding: 20px 0;
}
</style>
