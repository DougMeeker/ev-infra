const csvCell = (value) => {
  let text = String(value ?? '');
  if (/^[\t\r\n ]*[=+\-@]/.test(text)) {
    text = `'${text}`;
  }
  return `"${text.replace(/"/g, '""')}"`;
};

const formatStatusDate = (statusDate) => {
  if (!statusDate) return '';
  const dateParts = String(statusDate).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!dateParts) return statusDate;
  return `${Number(dateParts[2])}/${Number(dateParts[3])}/${dateParts[1]}`;
};

export function buildStatusReportCsv(statuses, steps, sites = []) {
  const stepDescriptions = new Map(
    (steps || []).map(step => [
      Number(step.step_order),
      step.description || step.title || '',
    ])
  );
  const sitesById = new Map(
    (sites || []).map(site => [String(site.id), site])
  );
  const rows = [
    ['Location', 'Address', 'City', 'Chargers in Project', 'Status', 'Last updated', 'Comment'],
    ...(statuses || []).map(status => {
      const site = sitesById.get(String(status.site_id)) || {};
      return [
        status.site_name || site.name || `Site ${status.site_id}`,
        site.address || '',
        site.city || '',
        site.charger_count_project ?? '',
        status.current_step == null
          ? 'Not Started'
          : (stepDescriptions.get(Number(status.current_step)) || ''),
        formatStatusDate(status.status_date),
        status.status_message || '',
      ];
    }),
  ];

  return rows.map(row => row.map(csvCell).join(',')).join('\r\n');
}
