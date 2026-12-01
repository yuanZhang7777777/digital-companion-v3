import { del, get } from './client'

/** 导出全部数据（JSON），由调用方负责保存为文件 */
export const exportAllData = () => get<Record<string, unknown>>('/data/export')

/** 清空全部数据；confirm 必须是用户亲自输入的确认短语，后端会再次校验 */
export const clearAllData = (confirm: string) => del<unknown>('/data', { confirm })
