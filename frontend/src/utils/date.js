const IST_FMT = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Kolkata',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

export function getISTDateString(offsetDays = 0) {
  const now = new Date();
  const target = new Date(now.getTime() + offsetDays * 86400000);
  return IST_FMT.format(target);
}

export function getStatusBadgeClass(status) {
  switch (status) {
    case 'Completed':
      return 'bg-emerald-100 text-emerald-800 border border-emerald-200';
    case 'Confirmed':
      return 'bg-teal-50 text-teal-700 border border-teal-200';
    case 'Pending':
      return 'bg-indigo-50 text-indigo-700 border border-indigo-200';
    case 'Cancellation requested':
      return 'bg-amber-50 text-amber-800 border border-amber-200';
    case 'Cancelled':
      return 'bg-rose-50 text-rose-700 border border-rose-200';
    case 'No-show':
      return 'bg-slate-200 text-slate-700 border border-slate-300';
    case 'Rescheduled':
      return 'bg-sky-50 text-sky-700 border border-sky-200';
    default:
      return 'bg-slate-100 text-slate-700 border border-slate-200';
  }
}
