import { api } from './client.js'

// Keep calendar/history calls separate from the page so the UI can consume them
// without duplicating authentication or date-to-check-in mapping.
export const calendarApi = {
  getMonth: (year, month) => api.calendar(year, month),
  saveDay: (logDate, values) => api.checkin({ ...values, log_date: logDate }),
  exportHistory: () => api.exportHistory(),
  getBedtime: (wakeTime) => api.bedtime(wakeTime),
}
