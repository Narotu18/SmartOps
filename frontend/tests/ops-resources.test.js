import { describe, expect, it, vi } from 'vitest'
import { effectScope, reactive, nextTick } from 'vue'
import { useAsyncResource } from '../src/composables/useAsyncResource.js'
import { useQueryPage } from '../src/composables/useQueryPage.js'
import { useNodeEventPage } from '../src/composables/useNodeEventPage.js'
import { formatNumber, formatPercent, formatKb, formatBytes } from '../src/utils/format.js'

function deferred() {
  let resolve, reject
  const promise = new Promise((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

describe('异步资源竞态保护', () => {
  it('旧成功响应不能覆盖新结果或结束新请求 loading', async () => {
    const first = deferred(), second = deferred()
    const resource = useAsyncResource(vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise))
    const a = resource.load(), b = resource.load()
    first.resolve('旧结果')
    await a
    expect(resource.loading.value).toBe(true)
    expect(resource.data.value).toBe(null)
    second.resolve('新结果')
    await b
    expect(resource.data.value).toBe('新结果')
    expect(resource.loading.value).toBe(false)
  })

  it('旧异常不覆盖最新结果，卸载后不更新数据', async () => {
    const old = deferred()
    const scope = effectScope()
    const resource = scope.run(() => useAsyncResource(vi.fn().mockReturnValueOnce(old.promise).mockResolvedValueOnce('新结果')))
    const a = resource.load()
    await resource.load()
    old.reject(new Error('旧错误'))
    await a
    expect(resource.error.value).toBe('')
    expect(resource.data.value).toBe('新结果')
    const late = deferred()
    const pendingResource = scope.run(() => useAsyncResource(() => late.promise))
    const b = pendingResource.load()
    scope.stop()
    late.resolve('卸载后')
    await b
    expect(pendingResource.data.value).toBe(null)
  })

  it('显示当前错误并允许重试', async () => {
    const resource = useAsyncResource(vi.fn().mockRejectedValueOnce(new Error('连接失败')).mockResolvedValueOnce('恢复'))
    await resource.load()
    expect(resource.error.value).toBe('连接失败')
    await resource.load()
    expect(resource.error.value).toBe('')
    expect(resource.data.value).toBe('恢复')
  })
})

describe('分页和筛选契约', () => {
  it('保留 false，剔除空值，切页保留筛选，改每页数量返回第一页', async () => {
    const loader = vi.fn().mockResolvedValue({ items: [{ id: 1 }], total: 55, summary: { total: 55 } })
    const resource = useQueryPage(loader)
    await resource.load(1, { monitor_enabled: false, status: '', cluster_id: null })
    expect(loader).toHaveBeenLastCalledWith({ monitor_enabled: false, page: 1, page_size: 20 })
    await resource.changePage(2)
    expect(loader).toHaveBeenLastCalledWith({ monitor_enabled: false, page: 2, page_size: 20 })
    await resource.changePageSize(50)
    expect(loader).toHaveBeenLastCalledWith({ monitor_enabled: false, page: 1, page_size: 50 })
    expect(resource.total.value).toBe(55)
    expect(resource.items.value).toEqual([{ id: 1 }])
    expect(resource.isEmpty.value).toBe(false)
  })

  it('节点切换清空旧数据，旧节点响应不能覆盖新节点', async () => {
    const first = deferred(), second = deferred()
    const loader = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const props = reactive({ nodeId: 1 })
    const scope = effectScope()
    const resource = scope.run(() => useNodeEventPage(props, loader, { severity: '' }))
    props.nodeId = 2
    await nextTick()
    second.resolve({ items: [{ id: 2 }], total: 1 })
    await second.promise
    await nextTick()
    first.resolve({ items: [{ id: 1 }], total: 1 })
    await first.promise
    await nextTick()
    expect(resource.items.value).toEqual([{ id: 2 }])
    expect(loader).toHaveBeenLastCalledWith(2, { page: 1, page_size: 20 })
    scope.stop()
  })

  it('时间范围校验和 ISO 参数', async () => {
    const loader = vi.fn().mockResolvedValue({ items: [], total: 0 })
    const scope = effectScope()
    const resource = scope.run(() => useNodeEventPage({ nodeId: 9 }, loader, { status: 'open' }))
    const start = new Date('2026-10-20T00:00:00Z'), end = new Date('2026-10-21T00:00:00Z')
    resource.range.value = [end, start]
    resource.search()
    expect(resource.validationError.value).not.toBe('')
    expect(loader).toHaveBeenCalledTimes(1)
    resource.range.value = [start, end]
    await resource.search()
    expect(loader).toHaveBeenLastCalledWith(9, { status: 'open', page: 1, page_size: 20, start: start.toISOString(), end: end.toISOString() })
    expect(resource.isEmpty.value).toBe(true)
    scope.stop()
  })
})

it('格式化支持 Decimal 字符串、零值与缺失值', () => {
  expect(formatPercent('12.34')).toBe('12.34%')
  expect(formatNumber(0)).toBe('0')
  expect(formatPercent(null)).toBe('—')
  expect(formatKb(1048576)).toBe('1.00 GiB')
  expect(formatBytes(1024)).toBe('1.00 KiB')
})
